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


def build_cfg(name: str, body: str) -> nx.DiGraph:
    # strip DECLARE section (vars only; no control flow) — keep from BEGIN
    m = re.search(r"(?is)\bBEGIN\b", body)
    if m:
        body = body[m.start():]
    toks = _tokenize(body)
    g = nx.DiGraph()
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
        while pos[0] < len(toks):
            t = peek()
            if t is None:
                break
            up = t.upper()
            if up in stop_kws:
                return frontier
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
                body_exits = parse_seq([loop.id], {"END"})
                nxt()                      # END
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                frontier = [loop.id]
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
                body_exits = parse_seq([loop.id], {"END"})
                nxt()
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                frontier = [loop.id]
                continue
            if up == "LOOP":               # bare LOOP ... EXIT WHEN ... END LOOP
                nxt()
                loop = Node("while", "LOOP (EXIT WHEN inside)")
                g.add_node(loop.id, n=loop)
                for pid in frontier:
                    g.add_edge(pid, loop.id)
                body_exits = parse_seq([loop.id], {"END"})
                nxt()
                if peek() and peek().upper() == "LOOP":
                    nxt()
                skip_semicolon()
                for be in body_exits:
                    g.add_edge(be, loop.id)
                frontier = [loop.id]
                continue
            if up == "IF":
                nxt()
                cond = read_until_kw("THEN")
                nxt()          # THEN
                br = Node("if", f"IF {cond}")
                g.add_node(br.id, n=br)
                for pid in frontier:
                    g.add_edge(pid, br.id)
                then_exits = parse_seq([br.id], {"ELSE", "ELSIF", "END"})
                merged = list(then_exits)
                while peek() and peek().upper() in ("ELSE", "ELSIF"):
                    kw = nxt().upper()
                    if kw == "ELSIF":
                        read_until_kw("THEN")
                        nxt()
                    merged += parse_seq([br.id], {"ELSE", "ELSIF", "END"})
                nxt()                      # END
                if peek() and peek().upper() == "IF":
                    nxt()
                skip_semicolon()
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
            frontier = [node.id]
        return frontier

    # top level: BEGIN ... END;
    if peek() and peek().upper() == "BEGIN":
        nxt()
    exits = parse_seq([entry.id], {"END"})
    for e in exits:
        g.add_edge(e, exit_.id)
    return g


def load_file(path: str):
    raw = open(path).read()
    meta = read_meta_headers(raw)
    clean = strip_line_comments(strip_block_comments(raw))
    out = []
    for idx, (name, body) in enumerate(split_procedures(clean)):
        Node.reset_ids()
        g = build_cfg(name, body)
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
