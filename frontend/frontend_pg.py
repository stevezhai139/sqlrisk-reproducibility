"""frontend_pg.py — PL/pgSQL frontend (P1 deliverable).

Parses the PL/pgSQL procedural skeleton into the same risk-IR the T-SQL
frontend produces, so every analyzer runs unchanged:

  CREATE [OR REPLACE] {PROCEDURE|FUNCTION} name(...) ... AS $$ ... $$
  DECLARE ... BEGIN ... END;
  WHILE <cond> LOOP ... END LOOP;
  LOOP ... EXIT WHEN <cond>; ... END LOOP;        (data-dependent unless counter)
  FOR <var> IN <query|range> LOOP ... END LOOP;   (row loop -> cursor_while)
  IF <cond> THEN ... [ELSE ...] END IF;

Dialect judgments supplied to analyzers:
  cursor loop  = FOR-IN-query loop or FETCH-driven loop
  counter loop = "<var> < literal" in cond + "<var> := <var> +/-" in body
  keyed query  = SELECT ... WHERE col = <loopvar>[.field]
"""
from __future__ import annotations
import re

import networkx as nx

from ir import Node, Proc
from .common import stmt_facts, read_meta_headers, strip_line_comments, strip_block_comments

DIALECTS = ("postgres", None)
KEYED_RE = re.compile(r"(?i)SELECT.*WHERE\s+[\w\.]+\s*=\s*[a-z_][\w]*(\.[\w]+)?\b")


class Dialect:
    name = "plpgsql"

    @staticmethod
    def is_counter_bounded(cond: str, body_sql: str) -> bool:
        m = re.search(r"(?i)\b([a-z_]\w*)\s*[<>]=?\s*\d", cond)
        if not m:
            return False
        var = re.escape(m.group(1))
        return bool(re.search(rf"(?i)\b{var}\s*:=\s*{var}\s*[+\-]", body_sql))


_PROC_HEAD = re.compile(
    r"(?is)CREATE\s+(?:OR\s+REPLACE\s+)?(?:PROCEDURE|FUNCTION)\s+([\w\.]+)\s*\(.*?\)"
    r".*?AS\s*\$\$(.*?)\$\$")


def split_procedures(sql_text: str):
    return [(m.group(1).strip(), m.group(2)) for m in _PROC_HEAD.finditer(sql_text)]


def _tokenize(body: str):
    body = re.sub(r";", " ; ", body)
    return body.split()


_DECL_LOCK_RE = re.compile(r"(?i)\bFOR\s+(?:NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)\b")


def build_cfg(name: str, body: str, exact: bool = False) -> nx.DiGraph:
    """exact=False: the graph of the accepted version, unchanged.
    exact=True (mode M): also the path around an IF without ELSE, exception
    handlers as alternatives that start where their block started, the jumps of
    EXIT and CONTINUE, ELSEIF as a spelling of ELSIF, a node for the condition of
    each ELSIF, and g.graph["unread"] = what the parser may have lost."""
    unread = []
    elsif = {"ELSIF", "ELSEIF"} if exact else {"ELSIF"}
    # strip DECLARE section (vars only; no control flow) — keep from BEGIN
    m = re.search(r"(?is)\bBEGIN\b", body)
    if m:
        if _DECL_LOCK_RE.search(body[:m.start()]):
            unread.append("locking cursor declared before BEGIN")
        body = body[m.start():]
    toks = _tokenize(body)
    g = nx.DiGraph(unread=unread)
    loops = []                 # exact: (loop node, exits by EXIT)
    entry, exit_ = Node("proc_entry", f"ENTRY {name}"), Node("proc_exit", "EXIT")
    g.add_node(entry.id, n=entry)
    g.add_node(exit_.id, n=exit_)
    pos = [0]

    def peek(k=0):
        return toks[pos[0] + k] if pos[0] + k < len(toks) else None

    def nxt():
        t = toks[pos[0]]
        pos[0] += 1
        return t

    def read_until_kw(*stop):
        words = []
        while pos[0] < len(toks) and peek().upper() not in stop:
            words.append(nxt())
        return " ".join(words)

    def read_simple():
        words = []
        while pos[0] < len(toks):
            t = nxt()
            words.append(t)
            if t == ";":
                break
        return " ".join(words).replace(" ;", ";")

    def skip_semicolon():
        if peek() == ";":
            nxt()

    def parse_seq(frontier, stop_kws):
        """Parse statements until one of stop_kws (consumed by caller)."""
        start = list(frontier)
        while pos[0] < len(toks):
            t = peek()
            if t is None:
                break
            up = t.upper()
            if up in stop_kws:
                return frontier
            if exact and up == "EXCEPTION":
                nxt()
                after = list(frontier)      # the block ended without an error
                while peek() and peek().upper() == "WHEN":
                    read_until_kw("THEN")
                    nxt()
                    after += parse_seq(start, {"END", "WHEN"})
                return after
            if up == "BEGIN":
                nxt()
                frontier = parse_seq(frontier, {"END"})
                nxt()          # END
                skip_semicolon()
                continue
            if up == "WHILE":
                nxt()
                cond = read_until_kw("LOOP")
                nxt()          # LOOP
                loop = Node("while", f"WHILE {cond}")
                g.add_node(loop.id, n=loop)
                for pid in frontier:
                    g.add_edge(pid, loop.id)
                loops.append((loop.id, []))
                body_exits = parse_seq([loop.id], {"END"})
                nxt()                      # END
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                _, jumps = loops.pop()
                frontier = [loop.id] + (body_exits + jumps if exact else [])
                continue
            if up == "FOR":
                nxt()
                header = read_until_kw("LOOP")
                nxt()          # LOOP
                is_row_loop = bool(re.search(r"(?i)\bIN\s+(SELECT|EXECUTE)", header)) \
                    or "FETCH" in header.upper()
                kind = "cursor_while" if is_row_loop else "while"
                loop = Node(kind, f"FOR {header}")
                g.add_node(loop.id, n=loop)
                for pid in frontier:
                    g.add_edge(pid, loop.id)
                loops.append((loop.id, []))
                body_exits = parse_seq([loop.id], {"END"})
                nxt()
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                _, jumps = loops.pop()
                frontier = [loop.id] + (body_exits + jumps if exact else [])
                continue
            if up == "LOOP":               # bare LOOP ... EXIT WHEN ... END LOOP
                nxt()
                loop = Node("while", "LOOP (EXIT WHEN inside)")
                g.add_node(loop.id, n=loop)
                for pid in frontier:
                    g.add_edge(pid, loop.id)
                loops.append((loop.id, []))
                body_exits = parse_seq([loop.id], {"END"})
                nxt()
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                _, jumps = loops.pop()
                frontier = [loop.id] + (body_exits + jumps if exact else [])
                continue
            if up == "IF":
                nxt()
                cond = read_until_kw("THEN")
                nxt()          # THEN
                br = Node("if", f"IF {cond}")
                g.add_node(br.id, n=br)
                for pid in frontier:
                    g.add_edge(pid, br.id)
                then_exits = parse_seq([br.id], {"ELSE", "END"} | elsif)
                merged = list(then_exits)
                has_else = False
                while peek() and peek().upper() in {"ELSE"} | elsif:
                    kw = nxt().upper()
                    has_else = has_else or kw == "ELSE"
                    if kw in elsif:
                        cond = read_until_kw("THEN")
                        nxt()
                        if exact:          # read only when the conditions before it are false
                            before, br = br, Node("if", f"IF {cond}")
                            g.add_node(br.id, n=br)
                            g.add_edge(before.id, br.id)
                    merged += parse_seq([br.id], {"ELSE", "END"} | elsif)
                nxt()                      # END
                if peek() and peek().upper() == "IF":
                    nxt()
                skip_semicolon()
                if exact and not has_else:
                    merged.append(br.id)
                if not any(True for _ in merged):
                    merged = [br.id]
                frontier = merged or [br.id]
                continue
            stmt = read_simple()
            if not stmt.strip() or stmt.strip() == ";":
                continue
            node = Node("stmt", stmt)
            g.add_node(node.id, n=node)
            for pid in frontier:
                g.add_edge(pid, node.id)
            if exact and loops:
                jump = re.match(r"(?i)(EXIT|CONTINUE)\b\s*(?!WHEN\b)(\w+)?", node.sql)
                for lid, jumps in (loops if jump and jump.group(2) else loops[-1:]):
                    if jump:
                        jumps.append(node.id)
                    if jump and jump.group(1).upper() == "CONTINUE":
                        g.add_edge(node.id, lid)
            frontier = [node.id]
        return frontier

    # top level: BEGIN ... END;
    if peek() and peek().upper() == "BEGIN":
        nxt()
    exits = parse_seq([entry.id], {"END"})
    for e in exits:
        g.add_edge(e, exit_.id)
    # CASE statements, FOREACH and labels end the body too early: say so (mode M)
    rest = [t for t in toks[pos[0]:] if t != ";"]
    if len(rest) > 1 and not (len(rest) == 2 and rest[0].upper() == "END"):
        unread.append("text after the END of the body: " + " ".join(rest[:6]))
    return g


def load_file(path: str, exact: bool = False):
    raw = open(path).read()
    meta = read_meta_headers(raw)
    clean = strip_line_comments(strip_block_comments(raw))
    out = []
    for idx, (name, body) in enumerate(split_procedures(clean)):
        Node.reset_ids()
        g = build_cfg(name, body, exact)
        proc = Proc(name=name, cfg=g, meta=meta[idx] if idx < len(meta) else {},
                    dialect=Dialect.name)
        for nid, d in g.nodes(data=True):
            if d["n"].kind in ("stmt", "while", "cursor_while", "if"):
                f = stmt_facts(d["n"].sql, DIALECTS, KEYED_RE)
                proc.facts[nid] = f
                for lt in f["lock_targets"]:
                    if lt not in proc.locks_ordered:
                        proc.locks_ordered.append(lt)
        out.append(proc)
    return out
