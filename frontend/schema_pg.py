"""schema_pg.py — PostgreSQL DDL frontend for the cross-object layer (P2).

Parses, from a case file that may mix DDL + procs:
  CREATE TABLE ... (inline REFERENCES / table-level FOREIGN KEY ... REFERENCES)
  CREATE TRIGGER name {BEFORE|AFTER} {INSERT|UPDATE|DELETE...} ON table
      ... EXECUTE {FUNCTION|PROCEDURE} fn()
  trigger-function bodies (via frontend_pg) -> tables they write

load_case(path) -> (SchemaModel, procs)  where procs EXCLUDES trigger
functions (their lock effects belong to whoever fires them).
"""
from __future__ import annotations
import re

from ir.schema import FK, SchemaModel, Trigger
from . import frontend_pg
from .common import strip_block_comments

_TABLE_RE = re.compile(r"(?is)CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w\.]+)\s*\((.*?)\)\s*;")
_INLINE_FK_RE = re.compile(r"(?is)\bREFERENCES\s+([\w\.]+)((?:\s*\([^)]*\))?(?:\s+ON\s+(?:UPDATE|DELETE)\s+\w+(?:\s+\w+)?)*)")
_TABLE_FK_RE = re.compile(r"(?is)FOREIGN\s+KEY\s*\([^)]*\)\s*REFERENCES\s+([\w\.]+)((?:\s*\([^)]*\))?(?:\s+ON\s+(?:UPDATE|DELETE)\s+\w+(?:\s+\w+)?)*)")


def _fk_actions(tail: str):
    up = re.search(r"(?i)ON\s+UPDATE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION)", tail or "")
    dl = re.search(r"(?i)ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION)", tail or "")
    return ((up.group(1).upper() if up else "NO ACTION"),
            (dl.group(1).upper() if dl else "NO ACTION"))
_TRIGGER_RE = re.compile(
    r"(?is)CREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\s+([\w\.]+)\s+(BEFORE|AFTER)\s+"
    r"([\w\s,]+?)\s+ON\s+([\w\.]+).*?EXECUTE\s+(?:FUNCTION|PROCEDURE)\s+([\w\.]+)\s*\(")


def load_case(path: str, exact: bool = False):
    raw = strip_block_comments(open(path).read())
    schema = SchemaModel()

    for m in _TABLE_RE.finditer(raw):
        tname, body = m.group(1).strip(), m.group(2)
        schema.tables.add(tname)
        for fk in _TABLE_FK_RE.finditer(body):
            ou, od = _fk_actions(fk.group(2))
            schema.fks.append(FK(child=tname, parent=fk.group(1).strip(),
                                 on_update=ou, on_delete=od))
        # inline REFERENCES not already captured by table-level form
        seen_parents = {f.parent for f in schema.fks if f.child == tname}
        for fk in _INLINE_FK_RE.finditer(_TABLE_FK_RE.sub("", body)):
            p = fk.group(1).strip()
            if p not in seen_parents:
                ou, od = _fk_actions(fk.group(2))
                schema.fks.append(FK(child=tname, parent=p, on_update=ou, on_delete=od))

    trig_specs = []
    for m in _TRIGGER_RE.finditer(raw):
        name, timing, events_raw, table, fn = (m.group(1), m.group(2).upper(),
                                               m.group(3), m.group(4).strip(),
                                               m.group(5).strip())
        events = tuple(e.strip().upper() for e in re.split(r"\bOR\b|,", events_raw, flags=re.I)
                       if e.strip())
        trig_specs.append((name, timing, events, table, fn))

    all_procs = frontend_pg.load_file(path, exact)
    fn_names = {fn for *_x, fn in trig_specs}
    by_name = {p.name.split(".")[-1]: p for p in all_procs}

    for name, timing, events, table, fn in trig_specs:
        fn_proc = by_name.get(fn.split(".")[-1])
        writes = []
        if fn_proc is not None:
            for f in fn_proc.facts.values():
                for t in f["tables_written"]:
                    if t not in writes:
                        writes.append(t)
        schema.triggers.append(Trigger(name=name, table=table, events=events,
                                       timing=timing, function=fn, fn_writes=writes))

    schema.all_procs = all_procs       # mode M reads the trigger functions again
    procs = [p for p in all_procs if p.name.split(".")[-1] not in fn_names]
    return schema, procs
