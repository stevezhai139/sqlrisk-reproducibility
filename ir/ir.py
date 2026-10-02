"""ir.py — dialect-agnostic risk-IR (the SP-CPG container, P1 form).

Design rule (P1): everything an analyzer touches lives HERE and is
dialect-free. Frontends (T-SQL / PL/pgSQL) parse source into this IR and
supply the few dialect-specific judgments as Dialect hooks. Analyzers never
see raw dialect syntax beyond the normalized facts.

Container = per-proc CFG (networkx DiGraph of Node) + per-node StmtFacts +
ordered lock list + ground-truth metadata. Serialization stays TEXT-first
(DOT / JSON / transition table) exactly as the spike established.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass, field

import networkx as nx

NODE_KINDS = ("stmt", "while", "cursor_while", "if", "proc_entry", "proc_exit")


class Node:
    _n = 0

    def __init__(self, kind: str, sql: str):
        assert kind in NODE_KINDS, kind
        self.id = f"n{Node._n}"
        Node._n += 1
        self.kind = kind
        self.sql = sql.strip()

    @classmethod
    def reset_ids(cls):
        cls._n = 0

    def label(self) -> str:
        s = re.sub(r"\s+", " ", self.sql).strip()
        return (s[:60] + "…") if len(s) > 60 else s


def new_facts(sql: str) -> dict:
    """Normalized per-statement facts. Frontends fill these; analyzers read them."""
    return {
        "sql": sql,
        "tables_read": [],
        "tables_written": [],
        "lock_targets": [],
        "recursive_cte": False,
        "cte_bounded": None,      # None = no recursive CTE; True/False otherwise
        "cartesian": False,
        "join_tables": [],
        "keyed_query": False,     # SELECT keyed by the enclosing loop/cursor variable
        "unbounded_dml": False,   # UPDATE/DELETE with no WHERE
        "correlated_subquery": False,
        "corr_detail": "",
        "cursor_opens": [],
        "cursor_closes": [],
        "lock_keys": [],
    }


StmtFacts = dict  # alias — facts are plain dicts keyed by node id


@dataclass
class Proc:
    name: str
    cfg: nx.DiGraph
    facts: dict = field(default_factory=dict)        # node_id -> facts dict
    locks_ordered: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)         # ground-truth header (PROC/RISK/SUBTYPE)
    dialect: str = "?"

    # -- container views -------------------------------------------------
    def nodes_of_kind(self, *kinds):
        return [n for n, d in self.cfg.nodes(data=True) if d["n"].kind in kinds]

    def body_sql_below(self, node_id) -> str:
        return " ".join(self.cfg.nodes[b]["n"].sql for b in nx.descendants(self.cfg, node_id)
                        if self.cfg.nodes[b]["n"].kind == "stmt")

    def has_cycle(self) -> bool:
        return not nx.is_directed_acyclic_graph(self.cfg)

    # -- text serialization (spike-identical shapes) ---------------------
    def serialize(self):
        g = self.cfg
        dot = [f'digraph "{self.name}" {{', "  rankdir=TB;"]
        trans = []
        for nid, d in g.nodes(data=True):
            dot.append(f'  {nid} [label="{d["n"].label()}", kind="{d["n"].kind}"];')
        for u, v in g.edges():
            dot.append(f"  {u} -> {v};")
            trans.append(f'{g.nodes[u]["n"].label()}  ->  {g.nodes[v]["n"].label()}')
        dot.append("}")
        js = {"nodes": [{"id": n, "kind": d["n"].kind, "sql": d["n"].sql}
                        for n, d in g.nodes(data=True)],
              "edges": [{"from": u, "to": v} for u, v in g.edges()]}
        return "\n".join(dot), json.dumps(js, indent=2), "\n".join(trans)
