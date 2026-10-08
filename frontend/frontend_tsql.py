"""frontend_tsql.py — T-SQL frontend (direct port of the P0 spike parser).

Kept as the regression baseline: same tokens (BEGIN/END/WHILE/IF/ELSE),
cursor loop = WHILE @@FETCH_STATUS, counter = @var vs literal + SET @var +/-.
"""
from __future__ import annotations
import re

import networkx as nx

from ir import Node, Proc
from .common import stmt_facts, read_meta_headers, strip_line_comments, strip_block_comments

DIALECTS = ("tsql", "postgres", None)
KEYED_RE = re.compile(r"(?i)SELECT.*WHERE\s+\w+\s*=\s*@\w+")


class Dialect:
    name = "tsql"

    @staticmethod
    def is_counter_bounded(cond: str, body_sql: str) -> bool:
        return bool(re.search(r"@\w+\s*[<>]=?\s*\d", cond)
                    and re.search(r"(?i)SET\s+@\w+\s*=\s*@\w+\s*[+\-]", body_sql))


def split_procedures(sql_text: str):
    procs = []
    for p in re.split(r"(?i)CREATE\s+PROCEDURE", sql_text)[1:]:
        # real-idiom hardening (corpus_real/adventureworks_tsql, 2026-09-01):
        # bracketed identifiers [dbo].[uspX] + parameter lists before AS
        # (known limit: a parameter default containing the word AS, e.g.
        #  CAST(... AS int), would end the parameter scan early)
        m = re.match(
            r"\s+((?:\[[^\]]+\]|\w+)(?:\.(?:\[[^\]]+\]|\w+))*)"
            r"[^;]*?\bAS\b\s+(.*)", p, re.S | re.I)
        if m:
            name = m.group(1).replace("[", "").replace("]", "").strip()
            procs.append((name, m.group(2)))
    return procs


def _tokenize(body: str):
    return re.sub(r";", " ; ", body).split()


def build_cfg(name: str, body: str) -> nx.DiGraph:
    toks = _tokenize(body)
    g = nx.DiGraph()
    entry, exit_ = Node("proc_entry", f"ENTRY {name}"), Node("proc_exit", "EXIT")
    g.add_node(entry.id, n=entry)
    g.add_node(exit_.id, n=exit_)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def nxt():
        t = toks[pos[0]]
        pos[0] += 1
        return t

    def read_simple():
        words = []
        while pos[0] < len(toks):
            t = nxt()
            words.append(t)
            if t == ";":
                break
        return " ".join(words).replace(" ;", ";")

    def read_cond_until_begin():
        words = []
        while pos[0] < len(toks) and peek().upper() != "BEGIN":
            words.append(nxt())
        return " ".join(words)

    def parse_block(prev_ids):
        if peek() and peek().upper() == "BEGIN":
            nxt()
        frontier = prev_ids
        while pos[0] < len(toks):
            t = peek()
            if t is None:
                break
            up = t.upper()
            if up == "END":
                nxt()
                return frontier
            if up == "WHILE":
                nxt()
                cond = read_cond_until_begin()
                is_cursor = "@@FETCH_STATUS" in cond.upper()
                loop = Node("cursor_while" if is_cursor else "while", f"WHILE {cond}")
                g.add_node(loop.id, n=loop)
                for pid in frontier:
                    g.add_edge(pid, loop.id)
                body_exits = parse_block([loop.id])
                for be in body_exits:
                    g.add_edge(be, loop.id)
                frontier = [loop.id]
                continue
            if up == "IF":
                nxt()
                cond = read_cond_until_begin()
                br = Node("if", f"IF {cond}")
                g.add_node(br.id, n=br)
                for pid in frontier:
                    g.add_edge(pid, br.id)
                then_exits = parse_block([br.id])
                merged = list(then_exits)
                if peek() and peek().upper() == "ELSE":
                    nxt()
                    merged += parse_block([br.id])
                else:
                    merged += [br.id]
                frontier = merged
                continue
            if up == "BEGIN":
                frontier = parse_block(frontier)
                continue
            stmt = read_simple()
            if not stmt.strip():
                continue
            node = Node("stmt", stmt)
            g.add_node(node.id, n=node)
            for pid in frontier:
                g.add_edge(pid, node.id)
            frontier = [node.id]
        return frontier

    exits = parse_block([entry.id])
    for e in exits:
        g.add_edge(e, exit_.id)
    return g


def load_file(path: str):
    raw = open(path).read()
    meta = read_meta_headers(raw)
    clean = strip_line_comments(strip_block_comments(raw, dialect="tsql"))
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
