"""schema.py — cross-object schema model (SP-CPG extension, P2).

Adds the implicit-flow layer of TRIGGER_VIEW_FK_EXTENSION.md:
  node types  : Table, FKConstraint, Trigger
  edge types  : FK_LOCK (child write -> shared lock on parent),
                FIRES   (write on T -> trigger fn body -> its writes)
Views (VIEW_EXPANDS) = secondary object, deferred per scope decision.

PG grounding note: the FK-induced lock in PostgreSQL is a FOR KEY SHARE
row lock taken on the referenced (parent) row during child INSERT/UPDATE
(PostgreSQL docs, row-level lock modes) — cite properly at related-work
time; conservative table-level treatment here, documented in the paper.
"""
from __future__ import annotations
from dataclasses import dataclass, field

import networkx as nx


@dataclass
class FK:
    child: str
    parent: str
    constraint: str = ""
    on_update: str = "NO ACTION"
    on_delete: str = "NO ACTION"


@dataclass
class Trigger:
    name: str
    table: str            # table whose write fires it
    events: tuple         # ("INSERT","UPDATE","DELETE") subset
    timing: str           # BEFORE/AFTER
    function: str         # trigger function name
    fn_writes: list = field(default_factory=list)   # tables the fn body writes


@dataclass
class SchemaModel:
    tables: set = field(default_factory=set)
    fks: list = field(default_factory=list)          # [FK]
    triggers: list = field(default_factory=list)     # [Trigger]

    # ---- implicit-edge queries -----------------------------------------
    def fk_parents_of(self, table: str) -> list:
        return [fk.parent for fk in self.fks if fk.child == table]

    def cascade_children_of(self, table: str) -> list:
        """Children the ENGINE will write when the parent row is updated/deleted
        (ON UPDATE/DELETE CASCADE) — a fully implicit write+lock edge."""
        return [fk.child for fk in self.fks if fk.parent == table
                and ("CASCADE" in (fk.on_update, fk.on_delete))]

    def triggers_on(self, table: str, event: str) -> list:
        return [t for t in self.triggers
                if t.table == table and event.upper() in t.events]

    def triggering_graph(self) -> nx.DiGraph:
        """Table-level graph: edge T -> W iff a trigger on T has a body
        writing W (classic Aiken–Widom/Baralis-style triggering graph)."""
        g = nx.DiGraph()
        g.add_nodes_from(self.tables)
        for t in self.triggers:
            for w in t.fn_writes:
                g.add_edge(t.table, w, trigger=t.name)
        return g
