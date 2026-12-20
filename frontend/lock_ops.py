"""lock_ops.py — what mode M needs to know about statements and tables.

Mode M (analyzers/modes.py) asks which row lock a statement takes. The answer
depends on the kind of the statement, on the columns that it sets and on the
keys that the schema declares. Modes E and I do not import this file.

Rule of this file: what cannot be read becomes None ("any column", "unknown
row") or a line in `unread`. It is never left out without a trace.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

_STRING_RE = re.compile(r"'(?:[^']|'')*'")
_LOCK_RE = re.compile(r"(?i)\bFOR (NO KEY UPDATE|UPDATE|KEY SHARE|SHARE)\b")
_DML_RE = re.compile(r"(?i)\b(UPDATE|INSERT INTO|DELETE FROM)\s+(?:ONLY )?([\w\.\"]+)")
_ANY_RE = re.compile(r"(?i)\b(?:UPDATE|INSERT|DELETE)\b")
# SELECT ... INTO v, RETURNING ... INTO v: PL/pgSQL targets, not tables
_INTO_RE = re.compile(r"(?i)(?<!INSERT)(?<!MERGE) INTO (?:STRICT )?[\w\.\"]+(?:\[[^\]]*\])*"
                      r"(?: ?, ?[\w\.\"]+(?:\[[^\]]*\])*)*")
_PREFIX_RE = re.compile(r"(?i)^(?:FOR [\w ,\.]+? IN (?:REVERSE )?|WHEN .*? THEN |RETURN QUERY |"
                        r"OPEN \w+ (?:(?:NO )?SCROLL )?(?:CURSOR )?FOR )")
_OPAQUE_RE = re.compile(r"(?i)\bEXECUTE\b|^CALL\b|\bMERGE INTO\b|^TRUNCATE\b|^LOCK\b")
_TRIGGER_RE = re.compile(
    r"(?is)CREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\s+([\w\.]+)\s+(BEFORE|AFTER)\s+"
    r"([\w\s,]+?)\s+ON\s+([\w\.]+).*?EXECUTE\s+(?:FUNCTION|PROCEDURE)\s+([\w\.]+)\s*\(")

LOCK_NAMES = {"UPDATE": "FU", "NO KEY UPDATE": "NKU", "SHARE": "SH", "KEY SHARE": "KS"}


def norm(name: str) -> str:
    return name.replace('"', "").split(".")[-1].strip().lower()


@dataclass
class Op:
    """One lock request of a statement on one table."""
    table: str
    kind: str                 # INSERT, UPDATE, DELETE or a mode of LOCK_NAMES
    set_cols: object = None   # columns named in SET; None = not known
    changed: object = None    # the same without "c = c"; None = not known
    keys: object = None       # names that choose the row; None = not known


@dataclass
class KeyedFK:
    child: str
    cols: frozenset
    parent: str
    refs: object              # referenced columns; None = not known
    on_update: str
    on_delete: str


@dataclass
class FiredTrigger:
    name: str
    table: str
    timing: str
    events: list              # [(event, columns of UPDATE OF or None)]
    found: bool
    ops: list = field(default_factory=list)
    new_cols: frozenset = frozenset()     # NEW.c := ... in the body


def _action(options, event):
    for o in options or []:
        m = re.match(rf"(?i)ON {event} (CASCADE|RESTRICT|SET NULL|SET DEFAULT|NO ACTION)", str(o))
        if m:
            return m.group(1).upper()
    return "NO ACTION"


class LockSchema:
    """Keys, foreign keys with their columns, and triggers with their events."""

    def __init__(self, ddl: str, procs):
        self.columns, self.keys, self.pk, self.unique = {}, {}, {}, set()
        self.fks, self.triggers, self.unread = [], [], []
        outside = re.sub(r"(?s)\$(\w*)\$.*?\$\1\$", "''", ddl)
        for m in re.finditer(r"(?is)\bCREATE\s+(?:UNLOGGED\s+)?TABLE\b[^;]*;|\bALTER\s+TABLE\b[^;]*;"
                             r"|\bCREATE\s+UNIQUE\s+INDEX\b[^;]*;", outside):
            self._read(m.group(0))
        for fk in self.fks:
            if fk.refs is None:
                fk.refs = self.pk.get(fk.parent)
        self._read_triggers(outside, procs)

    # -- tables and keys ---------------------------------------------------
    def _read(self, text):
        try:
            tree = sqlglot.parse_one(text, read="postgres")
        except Exception:
            tree = None
        if not isinstance(tree, (exp.Create, exp.Alter)):
            self.unread.append("DDL not read: " + " ".join(text.split())[:80])
            return
        if tree.args.get("kind") == "INDEX":
            idx = tree.this
            table = norm(idx.args["table"].name)
            params = idx.args.get("params")
            cols = [c.this for c in params.args.get("columns") or []]
            self.unique.add(table)
            if not params.args.get("where") and all(isinstance(c, exp.Column) for c in cols):
                self.keys.setdefault(table, set()).update(norm(c.name) for c in cols)
            return
        table = norm(tree.find(exp.Table).name)
        if isinstance(tree, exp.Create):
            if not tree.find(exp.ColumnDef):      # AS SELECT, PARTITION OF, LIKE
                self.unread.append("DDL not read: " + " ".join(text.split())[:80])
                return
            self.columns[table] = {norm(cd.name) for cd in tree.find_all(exp.ColumnDef)}
        for cd in tree.find_all(exp.ColumnDef):
            col = norm(cd.name)
            for c in cd.args.get("constraints") or []:
                if isinstance(c.kind, exp.PrimaryKeyColumnConstraint):
                    self._key(table, [col], True)
                elif isinstance(c.kind, exp.UniqueColumnConstraint):
                    self._key(table, [col], False)
                elif isinstance(c.kind, exp.Reference):
                    self._fk(table, [col], c.kind)
        for pk in tree.find_all(exp.PrimaryKey):
            self._key(table, [norm(c.name) for c in pk.expressions], True)
        for u in tree.find_all(exp.UniqueColumnConstraint):
            if isinstance(u.this, exp.Schema):
                self._key(table, [norm(c.name) for c in u.this.expressions], False)
        for f in tree.find_all(exp.ForeignKey):
            self._fk(table, [norm(c.name) for c in f.expressions], f.args.get("reference"))
        if tree.find(exp.ExcludeColumnConstraint):
            self.unique.add(table)

    def _key(self, table, cols, primary):
        self.unique.add(table)
        self.keys.setdefault(table, set()).update(cols)
        if primary:
            self.pk[table] = frozenset(cols)

    def _fk(self, child, cols, ref):
        target = ref.this
        refs = None
        if isinstance(target, exp.Schema):
            refs = frozenset(norm(c.name) for c in target.expressions) or None
        self.fks.append(KeyedFK(child, frozenset(cols), norm(ref.find(exp.Table).name), refs,
                                _action(ref.args.get("options"), "UPDATE"),
                                _action(ref.args.get("options"), "DELETE")))

    # -- triggers ------------------------------------------------------------
    def _read_triggers(self, ddl, procs):
        by_name = {norm(p.name): p for p in procs}
        found = list(_TRIGGER_RE.finditer(ddl))
        if len(re.findall(r"(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:CONSTRAINT\s+)?TRIGGER\b", ddl)) != len(found):
            self.unread.append("a CREATE TRIGGER statement was not read")
        for m in found:
            events = []
            for e in re.split(r"(?i)\s+OR\s+", " ".join(m.group(3).split())):
                of = re.match(r"(?i)UPDATE OF (.+)", e)
                events.append(("UPDATE", frozenset(norm(c) for c in of.group(1).split(",")))
                              if of else (e.strip().upper(), None))
            fn = by_name.get(norm(m.group(5)))
            t = FiredTrigger(norm(m.group(1)), norm(m.group(4)), m.group(2).upper(), events, fn is not None)
            if fn is None:
                self.unread.append(f"body of trigger function {norm(m.group(5))} not found")
            else:
                new = set()
                for _, d in fn.cfg.nodes(data=True):
                    if d["n"].kind.startswith("proc_"):
                        continue
                    ops, notes = statement_ops(d["n"].sql, self)
                    t.ops += ops
                    self.unread += notes
                    new |= {norm(c) for c in re.findall(r"(?i)\bNEW\.(\w+)\s*:?=", d["n"].sql)
                            if re.match(r"(?i)NEW\.", d["n"].sql)}
                self.unread += fn.cfg.graph.get("unread", [])
                t.new_cols = frozenset(new)
            self.triggers.append(t)

    def fires(self, table, event, set_cols):
        """Triggers of this event; UPDATE OF fires when SET names the column."""
        return [t for t in self.triggers if t.table == table and any(
            e == event and (of is None or set_cols is None or of & set_cols)
            for e, of in t.events)]


# -- statements ---------------------------------------------------------------
def _names(node, table_cols):
    """Names that a WHERE or VALUES clause compares or stores; columns of the
    target table are left out. Without the DDL of the table, the left side of
    each comparison is taken for the column."""
    if node is None:
        return None
    skip = set()
    if not table_cols:
        for c in node.find_all(exp.Predicate):
            if isinstance(c.this, exp.Column):
                skip.add(id(c.this))
    names = set()
    for c in node.find_all(exp.Column):
        if id(c) in skip or (table_cols and not c.table and norm(c.name) in table_cols):
            continue
        names.add((c.table + "." if c.table else "").lower() + c.name.lower())
    if not names and any(not isinstance(p, exp.EQ) for p in node.find_all(exp.Predicate)):
        return None                       # a range of constants: which rows is unknown
    return frozenset(names)


def _set_columns(eqs, target):
    named, changed = set(), set()
    for e in eqs:
        if not isinstance(e, exp.EQ):
            return None, None
        left = {norm(c.table or c.name) for c in e.this.find_all(exp.Column)}
        if not left:
            return None, None
        named |= left
        r = e.expression
        same = (isinstance(e.this, exp.Column) and isinstance(r, exp.Column) and not e.this.table
                and norm(r.name) in left and (not r.table or norm(r.table) in target))
        if not same:
            changed |= left
    return frozenset(named), frozenset(changed)


def _walk(node, schema, out):
    """CTEs first, then the statement itself."""
    w = node.args.get("with_") or node.args.get("with")
    for cte in (w.expressions if w else []):
        _walk(cte.this, schema, out)
    if isinstance(node, (exp.Update, exp.Insert, exp.Delete)):
        target = node.this if isinstance(node.this, exp.Table) else node.this.this
        table = norm(target.name)
        cols = schema.columns.get(table)
        if isinstance(node, exp.Update):
            named, changed = _set_columns(node.expressions, {table, norm(target.alias or table)})
            out.append(Op(table, "UPDATE", named, changed, _names(node.args.get("where"), cols)))
        elif isinstance(node, exp.Delete):
            out.append(Op(table, "DELETE", None, None, _names(node.args.get("where"), cols)))
        else:
            src = node.expression
            keys = _names(src if isinstance(src, exp.Values) else
                          src.args.get("where") if isinstance(src, exp.Select) else None, None)
            out.append(Op(table, "INSERT", None, None, keys))
            conflict = node.args.get("conflict")
            if conflict is not None and conflict.expressions:      # ON CONFLICT DO UPDATE
                named, changed = _set_columns(conflict.expressions, {table})
                out.append(Op(table, "UPDATE", named, changed, keys))
    for sel in node.find_all(exp.Select):
        if sel.find_ancestor(exp.CTE) is not node.find_ancestor(exp.CTE):
            continue                                                # read with its own CTE
        for lock in sel.args.get("locks") or []:
            kind = {(True, True): "NKU", (True, False): "FU", (False, False): "SH",
                    (False, True): "KS"}[bool(lock.args.get("update")), bool(lock.args.get("key"))]
            ctes = {norm(c.alias) for c in sel.root().find_all(exp.CTE)}
            of = {norm(t.name) for t in lock.expressions}
            for part in [sel.args.get("from_") or sel.args.get("from")] + (sel.args.get("joins") or []):
                for t in (part.find_all(exp.Table) if part is not None else []):
                    if isinstance(t.this, exp.Identifier) and norm(t.name) not in ctes and \
                            (not of or norm(t.alias_or_name) in of):
                        table = norm(t.name)
                        out.append(Op(table, kind, None, None,
                                      _names(sel.args.get("where"), schema.columns.get(table))))


def statement_ops(sql: str, schema):
    """(lock requests in the order of the text, notes on what was not read)."""
    text = re.sub(r"\s+", " ", sql).strip().rstrip("; ")
    bare = _STRING_RE.sub("''", text)
    notes = []
    if _OPAQUE_RE.search(bare):
        notes.append("statement not modelled: " + text[:60])
    seen = text if notes else bare              # dynamic SQL: look into the string
    if not (_ANY_RE.search(seen) or _LOCK_RE.search(seen)):
        return [], notes
    body = _PREFIX_RE.sub("", text)
    body = re.sub(r"(?i)^PERFORM ", "SELECT ", body)
    body = _INTO_RE.sub("", body)
    out, tree = [], None
    if not notes:
        try:
            tree = sqlglot.parse_one(body, read="postgres")
        except Exception:
            tree = None
    if tree is not None and not isinstance(tree, exp.Command):
        _walk(tree, schema, out)
        wanted = len(re.findall(r"(?i)\b(?:INSERT INTO|DELETE FROM)\b|(?<!DO )(?<!FOR )(?<!KEY )\bUPDATE\b", bare))
        got = sum(o.kind in ("INSERT", "UPDATE", "DELETE") for o in out) - \
            len(re.findall(r"(?i)\bDO UPDATE\b", bare))
        if got >= wanted and (out or not _LOCK_RE.search(bare)):
            return out, notes
        out = []
    # not parsed: table and kind from the text, columns and row unknown
    for m in _DML_RE.finditer(seen):
        if m.group(2).upper() != "SET":
            out.append(Op(norm(m.group(2)), m.group(1).split()[0].upper()))
    lock = _LOCK_RE.search(seen)
    if lock:
        for m in re.finditer(r"(?i)\b(?:FROM|JOIN) ([\w\.\"]+)", seen):
            out.append(Op(norm(m.group(1)), LOCK_NAMES[lock.group(1).upper()]))
    if not out and _ANY_RE.search(bare):
        notes.append("write not read: " + text[:60])
    return out, notes
