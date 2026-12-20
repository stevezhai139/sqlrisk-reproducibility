"""modes.py — the three configurations of the deadlock checks (KST revision).

E  only the locks that the statements request: the explicit graph of
   analyzers.py and the swap check without a schema
I  the accepted version, unchanged: implicit.py as it was submitted
M  the changed version: a lock is added only when that kind of statement takes
   it, two locks conflict only where PostgreSQL 16 says so (13.3.2, Table 13.3),
   COMMIT and ROLLBACK end the held locks, the branches of an IF are
   alternatives, and the swap check reads its keys from WHERE and VALUES

M gives two answers. RISK: the cycle stands on locks that M is sure about.
DEFER: there is no such cycle, but there is one when the cases that M cannot
decide are added (the notes below), or both calls can upgrade a lock on one
table, or a statement was not read. A lock that carries one of these notes is
left out of the RISK answer; when there is no RISK it gives a DEFER. Some
deadlocks get no answer at all; the second amendment of the preregistration,
section 3, lists the known ones.
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from itertools import combinations_with_replacement, islice

import networkx as nx

from frontend.lock_ops import LockSchema, Op, statement_ops
from .analyzers import deadlock_scan
from .implicit import implicit_deadlock_risks, swap_instance_deadlock_risks

MODES = ("E", "I", "M")

# requested and held modes that make a transaction wait (Table 13.3)
CONFLICTS = {"KS": {"FU"}, "SH": {"NKU", "FU"}, "NKU": {"SH", "NKU", "FU"},
             "FU": {"KS", "SH", "NKU", "FU"}}
STRENGTH = {"KS": 0, "SH": 1, "NKU": 2, "FU": 3, "INS": 3}
MODE_NAMES = {"KS": "FOR KEY SHARE", "SH": "FOR SHARE", "NKU": "FOR NO KEY UPDATE",
              "FU": "FOR UPDATE", "INS": "new row"}

# notes: why a lock or an order counts only for DEFER
LATER = "a lock that a trigger or cascade causes one level further on"
NULLED = "SET NULL or SET DEFAULT changes the child rows"
CHECKED = "NO ACTION or RESTRICT check reads the child rows"
AGAIN = "the table was locked before in this transaction, at least as strongly"
LOOP = "needs a second pass of a loop"
BEFORE = "a BEFORE trigger writes before the row itself is locked"
CTE = "order of the parts of one WITH statement is not fixed"
UPGRADE = "each call can hold the weaker lock on the same row and then wait for the stronger one"
ROWS = "two locks on one table whose rows M cannot compare, or that the swap check does not count"

_END_TX_RE = re.compile(r"(?i)^(COMMIT|ROLLBACK)\b(?!\s+TO\b)")
MAX_CYCLES = 1000


@dataclass
class Lock:
    table: str
    mode: str
    why: str           # "statement" or the engine rule that adds the lock
    stmt: str
    node: str
    pos: int           # order inside the statement
    root: int          # which part of a WITH statement caused it
    keys: object
    note: str = ""
    writes: bool = False   # the UPDATE or DELETE itself, or a write of a trigger


# -- which locks one statement takes ------------------------------------------
def row_mode(op, schema):
    if op.kind == "INSERT":
        return "INS"
    if op.kind == "DELETE":
        return "FU"
    if op.kind != "UPDATE":
        return op.kind                            # SELECT ... FOR <mode>
    if op.changed is None or op.table not in schema.columns:
        return "FU"                               # unknown: the stronger mode
    changed = op.changed | _rewritten(op, schema)
    return "FU" if changed & schema.keys.get(op.table, set()) else "NKU"


def _rewritten(op, schema):
    """Columns that a BEFORE trigger assigns through NEW."""
    return frozenset().union(*(t.new_cols for t in schema.fires(op.table, op.kind, op.set_cols)
                               if t.timing == "BEFORE"))


def _touches(op, schema, cols):
    if op.changed is None or cols is None:
        return True
    return bool((op.changed | _rewritten(op, schema)) & cols)


def expand(op, schema, why="statement", note="", seen=()):
    """The lock of the operation itself, then those that the engine adds:
    [(table, mode, why, note)]."""
    out = [(op.table, row_mode(op, schema), why, note)]
    if op.kind not in ("INSERT", "UPDATE", "DELETE") or (op.kind, op.table) in seen:
        return out
    seen = seen + ((op.kind, op.table),)
    deeper = note or (LATER if why != "statement" else "")
    for fk in schema.fks:
        if fk.child == op.table and (op.kind == "INSERT" or
                                     op.kind == "UPDATE" and _touches(op, schema, fk.cols)):
            out.append((fk.parent, "KS", f"foreign key {fk.child} to {fk.parent}", deeper))
    for fk in schema.fks:
        if fk.parent != op.table or op.kind == "INSERT" or \
                op.kind == "UPDATE" and not _touches(op, schema, fk.refs):
            continue
        action = fk.on_delete if op.kind == "DELETE" else fk.on_update
        rule = f"ON {op.kind} {action} from {fk.parent} to {fk.child}"
        if action == "CASCADE":
            child = Op(fk.child, op.kind, fk.cols, fk.cols)
            out += expand(child, schema, rule, deeper, seen)
        elif action.startswith("SET"):
            out += expand(Op(fk.child, "UPDATE", fk.cols, fk.cols), schema, rule, deeper or NULLED, seen)
        else:
            out.append((fk.child, "KS", rule, deeper or CHECKED))
    for trg in schema.fires(op.table, op.kind, op.set_cols):
        for o in trg.ops:
            out += expand(o, schema, f"{trg.timing} trigger {trg.name}", deeper, seen)
    return out


def conflict(a: Lock, b: Lock, schema):
    """Does a request for b wait while another transaction holds a (or the
    reverse; the table is symmetric)? Unknown counts as yes."""
    if "INS" in (a.mode, b.mode):
        if CHECKED in (a.note, b.note):
            return False            # the check cannot see another's new row
        if a.mode == b.mode:        # two new rows meet only in a unique index
            return a.table in schema.unique or a.table not in schema.columns
        return True                 # kept on purpose, see the same amendment, section 3
    return b.mode in CONFLICTS[a.mode]


# -- which locks are held together --------------------------------------------
class Flow:
    """The locks of one procedure and the paths between its statements."""

    def __init__(self, proc, schema):
        g = proc.cfg
        self.name, self.g = proc.name, g
        self.rank = {n: i for i, n in enumerate(g.nodes)}
        self.entry = next(iter(g.nodes))
        self.cuts, self.at, self.unread = set(), {}, list(g.graph.get("unread", []))
        self.guessed = []      # UPDATEs whose columns are unknown: every edge is kept
        for nid, d in g.nodes(data=True):
            if d["n"].kind.startswith("proc_"):
                continue
            sql = " ".join(d["n"].sql.split())
            if _END_TX_RE.match(sql):
                self.cuts.add(nid)
                continue
            ops, notes = statement_ops(sql, schema)
            self.unread += notes
            self.guessed += [sql for op in ops if op.kind == "UPDATE" and op.changed is None]
            locks = []
            for r, op in enumerate(ops):
                for table, mode, why, note in expand(op, schema):
                    writes = why.startswith(("AFTER", "BEFORE")) or \
                        why == "statement" and op.kind in ("UPDATE", "DELETE")
                    locks.append(Lock(table, mode, why, sql, nid, len(locks), r, op.keys, note, writes))
            if locks:
                self.at[nid] = locks
        self.locks = [lk for ls in self.at.values() for lk in ls]

    def path(self, sources, target, closed, loops):
        """Is there a path with at least one step from a source to the target
        that does not go through a closed node? loops=False: in text order."""
        todo, seen = list(sources), set()
        while todo:
            u = todo.pop()
            for v in self.g.successors(u):
                if not loops and self.rank[v] <= self.rank[u]:
                    continue
                if v == target:
                    return True
                if v not in seen and v not in closed:
                    seen.add(v)
                    todo.append(v)
        return False

    def order(self, x, y):
        """'' when x is held while y is requested on some path in text order, a
        note when only an undecided order gives that, None when no path does."""
        if x.node == y.node:
            if x.pos < y.pos:
                return ""
            if x.root != y.root:
                return CTE
            if x.why.startswith("BEFORE") and y.why == "statement":
                return BEFORE
        elif self.path([x.node], y.node, self.cuts, False):
            return ""
        return LOOP if self.path([x.node], y.node, self.cuts, True) else None

    def first_request(self, x, y):
        """Can y be the first lock on its table, at that strength, in a
        transaction that already holds x? When x is on the same table (an
        upgrade), an earlier lock counts only if it names the same row."""
        def strong(node, before=None):
            return any(z.table == y.table and not z.note and STRENGTH[z.mode] >= STRENGTH[y.mode]
                       and (x.table != y.table or z.keys == y.keys is not None)
                       and (before is None or z.pos < before) for z in self.at.get(node, []))
        if strong(y.node, y.pos) or (x.node != y.node and strong(x.node)):
            return False
        closed = {n for n in self.at if n != y.node and strong(n)} | self.cuts
        starts = [self.entry, *self.cuts]
        return (self.path(starts, x.node, closed, False) and
                (x.node == y.node or self.path([x.node], y.node, closed, False)))

    def pairs(self):
        """(held lock, requested lock, note) for two different tables."""
        best = {}
        for x in self.locks:
            for y in self.locks:
                if x.table == y.table:
                    continue
                note = self.order(x, y)
                if note is None:
                    continue
                note = x.note or y.note or note
                if not note and not self.first_request(x, y):
                    note = AGAIN
                key = (x.table, x.mode, y.table, y.mode, CHECKED in (x.note, y.note))
                if key not in best or best[key][2] and not note:
                    best[key] = (x, y, note)
        return list(best.values())

    def upgrades(self):
        """(held lock, stronger request, note) on one table. New rows are left
        out: no other transaction can hold a lock on them."""
        for x in self.locks:
            for y in self.locks:
                if x.table == y.table and y.mode != "INS" and STRENGTH[x.mode] < STRENGTH[y.mode]:
                    note = self.order(x, y)
                    if note == LOOP or note is not None and self.first_request(x, y):
                        yield x, y, x.note or y.note or note or UPGRADE


# -- M: cycles and swaps ------------------------------------------------------
def _edge(flow, x, y, note):
    e = {"procedure": flow.name,
         "holds": {"table": x.table, "mode": MODE_NAMES[x.mode], "why": x.why, "statement": x.stmt},
         "requests": {"table": y.table, "mode": MODE_NAMES[y.mode], "why": y.why, "statement": y.stmt}}
    if note:
        e["note"] = note
    return e


def _chains(sides, schema, two_calls, sure):
    """Closed chains of pairs: each transaction requests what the next holds."""
    nodes = [(i, f, *p) for i, f in enumerate(sides) for p in f.pairs() if not (sure and p[2])]
    g = nx.DiGraph()
    for a, (i, _, _, want, _) in enumerate(nodes):
        for b, (j, _, held, _, _) in enumerate(nodes):
            if want.table == held.table and conflict(held, want, schema):
                g.add_edge(a, b)
    bound = 2 if two_calls else max(4, len(sides))
    out, seen = [], set()
    for cyc in islice(nx.simple_cycles(g, length_bound=bound), MAX_CYCLES):
        chain = [nodes[k] for k in cyc]
        if two_calls and len(sides) == 2 and chain[0][0] == chain[1][0]:
            continue                        # the two clients call different procedures
        key = frozenset((f.name, x.table, y.table) for _, f, x, y, _ in chain)
        if key not in seen:
            seen.add(key)
            out.append([_edge(f, x, y, note) for _, f, x, y, note in chain])
    return out


def m_cycles(flows, schema, two_calls=False):
    """(risk cycles, deferred cycles and upgrades, statements not read)."""
    risk = _chains(flows, schema, two_calls, True)
    wide = [] if risk else _chains(flows, schema, two_calls, False)
    wide += m_upgrades([flows] if two_calls and len(flows) == 2 else
                       combinations_with_replacement(flows, 2), schema)
    return risk, wide, schema.unread + [u for f in flows for u in f.unread]


def m_upgrades(pairs, schema):
    """Two calls that hold compatible locks on one table and then both request a
    stronger one there that the lock of the other blocks: one chain per table."""
    out = {}
    for f, g in pairs:
        for x, y, n in f.upgrades():
            for z, w, m in g.upgrades():
                if x.table == z.table and not conflict(x, z, schema) and \
                        conflict(z, y, schema) and conflict(x, w, schema):
                    out.setdefault((f.name, g.name, x.table), [_edge(f, x, y, n), _edge(g, z, w, m)])
    return list(out.values())


def m_swaps(flow, schema):
    """Two calls of one procedure that lock two rows of one table in opposite
    orders: (risk, deferred). Equal names are taken for the same row."""
    risk, wide, seen = [], [], set()
    for x in flow.locks:
        for y in flow.locks:
            if x.table != y.table or not conflict(x, y, schema):
                continue
            note = flow.order(x, y)
            if note is None or frozenset() in (x.keys, y.keys):
                continue                    # constants: the same row in every call
            if note != LOOP and ((x.node, x.root) == (y.node, y.root) or x.keys == y.keys is not None):
                continue
            known = x.writes and y.writes and x.keys is not None and y.keys is not None
            note = x.note or y.note or note or ("" if known else ROWS)
            key = (x.table, bool(note))
            if key not in seen:
                seen.add(key)
                (wide if note else risk).append([_edge(flow, x, y, note)])
    return risk, [] if risk else wide


# -- one interface for the three modes ----------------------------------------
def has_ddl(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    return text, bool(re.search(r"(?i)CREATE\s+(TABLE|TRIGGER)", text))


def load(path, mode):
    """(schema of the accepted version or None, procedures, LockSchema or None)"""
    from frontend import frontend_pg, schema_pg
    text, ddl = has_ddl(path)
    if ddl:
        schema, procs = schema_pg.load_case(path, mode == "M")
        everything = schema.all_procs
    else:
        schema, procs = None, frontend_pg.load_file(path, mode == "M")
        everything = procs
    if mode != "M":
        return schema, procs, None
    from frontend.common import strip_block_comments
    return schema, procs, LockSchema(strip_block_comments(text), everything)


def deadlock_findings_m(procs, locks):
    """Risk records per procedure, in the form of implicit_deadlock_risks."""
    found = {p.name: [] for p in procs}

    def add(verdict, chains, kind):
        for chain in chains:
            for name in sorted({e["procedure"] for e in chain}):
                found[name].append({"type": "deadlock", "verdict": verdict, "subtype": "structural",
                                    "detail": f"{kind}: " + "; ".join(map(edge_text, chain)),
                                    "chain": chain})
    flows = [Flow(p, locks) for p in procs]
    risk, wide, unread = m_cycles(flows, locks)
    add("RISK", risk, "lock cycle")
    add("DEFER", wide, "lock cycle, undecided")
    for f in flows:
        risk, wide = m_swaps(f, locks)
        add("RISK", risk, "two calls in opposite row order")
        add("DEFER", wide, "two calls in opposite row order, undecided")
        for u in unread:
            found[f.name].append({"type": "deadlock", "verdict": "DEFER",
                                  "subtype": "structural", "detail": u})
    return found


def edge_text(e):
    return (f"{e['procedure']} holds {e['holds']['table']} ({e['holds']['mode']}, {e['holds']['why']}) "
            f"and requests {e['requests']['table']} ({e['requests']['mode']}, {e['requests']['why']})"
            + (f" [{e['note']}]" if e.get("note") else ""))


def _plain_edges(cycle, procs, orders, provenance):
    """The edges of a cycle of mode E or I, with the statement behind each lock."""
    def lock(p, table):
        why = provenance.get(p.name, {}).get(table)
        source = why[1] if why and why[0] in ("fk", "cascade") else table
        for nid, d in p.cfg.nodes(data=True):
            f = p.facts.get(nid)
            if f and (source in f["lock_targets"] or why and why[0] == "trigger" and f["tables_written"]):
                return {"table": table, "mode": "not looked at", "statement": " ".join(d["n"].sql.split()),
                        "why": "statement" if not why else f"{why[0]} {why[1]}"}
        return {"table": table, "mode": "not looked at", "statement": "", "why": str(why)}
    return [{"procedure": p.name, "holds": lock(p, a), "requests": lock(p, b)}
            for a, b in zip(cycle, cycle[1:] + cycle[:1]) for p in procs
            if (a, b) in list(zip(orders[p.name], orders[p.name][1:]))]


def analyse_pair(path, first, second, mode):
    """What one mode reports when client 1 calls `first` and client 2 `second`.
    The swap check speaks about two calls of one procedure, so it counts only
    when both clients call the same one; otherwise it is listed apart."""
    schema, procs, locks = load(path, mode)
    by_name = {p.name.split(".")[-1].lower(): p for p in procs}
    missing = [n for n in (first, second) if n.lower() not in by_name]
    if missing:
        raise ValueError(f"procedure not found in {path}: {missing}; found {sorted(by_name)}")
    pair = [by_name[first.lower()]] + ([by_name[second.lower()]] if second.lower() != first.lower() else [])
    out = {"foreign_keys": len(locks.fks if locks else schema.fks if schema else []),
           "triggers": len(locks.triggers if locks else schema.triggers if schema else []),
           "deferred": [], "unread": [], "columns_unknown": []}
    if mode == "M":
        flows = [Flow(p, locks) for p in pair]
        out["cycles"], out["deferred"], out["unread"] = m_cycles(flows, locks, two_calls=True)
        out["columns_unknown"] = [u for f in flows for u in f.guessed]
        swaps = {f.name: m_swaps(f, locks) for f in flows}
        out["swaps"] = [c for s in swaps.values() for c in s[0]]
        if len(pair) == 1:
            out["deferred"] = out["deferred"] + [c for s in swaps.values() for c in s[1]]
    else:
        if mode == "E" or schema is None:
            _, cycles = deadlock_scan(pair)
            orders, why = {p.name: p.locks_ordered for p in pair}, {}
        else:
            _, res = implicit_deadlock_risks(pair, schema)
            cycles, orders, why = res["augmented"][1], res["orders_aug"], res["provenance"]
        turned = sorted(c[c.index(min(c)):] + c[:c.index(min(c))] for c in cycles)   # fixed order
        out["cycles"] = [_plain_edges(c, pair, orders, why) for c in turned]
        out["swaps"] = [r["detail"] for p in pair
                        for r in swap_instance_deadlock_risks(p, None if mode == "E" else schema)]
    if len(pair) == 2:
        out["swaps_of_one_procedure"] = out.pop("swaps")
        out["swaps"] = []
    else:
        out["swaps_of_one_procedure"] = []
    out["warned"] = bool(out["cycles"] or out["swaps"])
    out["deferred_only"] = not out["warned"] and bool(out["deferred"] or out["unread"])
    return out
