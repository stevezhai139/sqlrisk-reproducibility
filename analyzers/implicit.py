"""implicit.py — cross-object implicit-flow risks (P2; the paper's edge).

AP1+  implicit-lock deadlock: augment each proc's lock-acquisition order with
      (a) FK_LOCK  — a write on child C takes a shared lock on parent P
      (b) FIRES    — a write on T runs its triggers; the trigger body's lock
          targets are acquired within the same statement
      then the EXISTING wait-for cycle detection runs unchanged. Cycles that
      exist only after augmentation are exactly the "invisible" deadlocks.

AP9   trigger-cascade non-termination: cycle in the table-level triggering
      graph (classic active-rule result — Aiken–Widom–Hellerstein 1992,
      Baralis et al.; our delta = unified container + hybrid pipeline, and
      engine caps mask but do not fix it).
"""
from __future__ import annotations
import networkx as nx


def augment_locks(proc, schema):
    """Return (augmented_lock_order, provenance) — explicit order preserved,
    implicit targets inserted right after the write that induces them."""
    aug, prov = [], {}

    def add(t, why):
        if t not in aug:
            aug.append(t)
            if why:
                prov[t] = why

    # walk statements in CFG insertion order (= program order from the parser)
    for nid, d in proc.cfg.nodes(data=True):
        if d["n"].kind not in ("stmt", "while", "cursor_while", "if"):
            continue
        f = proc.facts.get(nid)
        if not f:
            continue
        for t in f["lock_targets"]:
            add(t, None)                                   # explicit
            for parent in schema.fk_parents_of(t):
                add(parent, ("fk", t))                     # FK_LOCK
            for child in schema.cascade_children_of(t):    # CASCADE_WRITE
                add(child, ("cascade", t))                 # engine writes child for us
            for trg in schema.triggers_on(t, "INSERT") + \
                       schema.triggers_on(t, "UPDATE") + \
                       schema.triggers_on(t, "DELETE"):
                for w in trg.fn_writes:
                    add(w, ("trigger", trg.name))          # FIRES
    return aug, prov


def deadlock_scan_implicit(procs, schema):
    """Wait-for graphs with and without the implicit layer."""
    def scan(orders):
        wf = nx.DiGraph()
        for name, locks in orders.items():
            for a, b in zip(locks, locks[1:]):
                wf.add_edge(a, b, proc=name)
        return wf, list(nx.simple_cycles(wf))

    explicit = {p.name: list(p.locks_ordered) for p in procs}
    prov_all = {}
    augmented = {}
    for p in procs:
        aug, prov = augment_locks(p, schema)
        augmented[p.name] = aug
        prov_all[p.name] = prov
    wf_e, cyc_e = scan(explicit)
    wf_a, cyc_a = scan(augmented)
    return {"explicit": (wf_e, cyc_e), "augmented": (wf_a, cyc_a),
            "orders_aug": augmented, "provenance": prov_all}


def implicit_deadlock_risks(procs, schema):
    """AP1+ risk records; marks cycles invisible to the explicit-only scan."""
    res = deadlock_scan_implicit(procs, schema)
    _, cyc_e = res["explicit"]
    _, cyc_a = res["augmented"]
    explicit_sets = [frozenset(c) for c in cyc_e]
    risks_by_proc = {p.name: [] for p in procs}
    for cyc in cyc_a:
        invisible = frozenset(cyc) not in explicit_sets
        for p in procs:
            locks = res["orders_aug"][p.name]
            if any(t in cyc for t in locks):
                imp = {t: res["provenance"][p.name][t]
                       for t in locks if t in res["provenance"][p.name] and t in cyc}
                risks_by_proc[p.name].append({
                    "type": "deadlock", "verdict": "RISK", "subtype": "structural",
                    "implicit_only": invisible,
                    "detail": (f"lock order {locks} participates in wait-for cycle "
                               f"{cyc}" + (f"; implicit edges {imp}" if imp else "")
                               + ("; INVISIBLE to per-statement analysis" if invisible else ""))})
    return risks_by_proc, res


def trigger_cascade_risks(schema):
    """AP9: cycles in the triggering graph."""
    tg = schema.triggering_graph()
    cycles = list(nx.simple_cycles(tg))
    risks = []
    for cyc in cycles:
        trgs = [tg.edges[u, v].get("trigger") for u, v in zip(cyc, cyc[1:] + cyc[:1])
                if tg.has_edge(u, v)]
        risks.append({"type": "trigger_cascade", "verdict": "RISK", "subtype": "structural",
                      "detail": (f"cycle in triggering graph {cyc} via triggers {trgs}; "
                                 "engine nesting caps mask (error at depth), not fix"),
                      "cycle": cyc})
    return risks, tg


def swap_instance_deadlock_risks(proc, schema=None):
    """Row-granularity hold-and-wait (the registration Add/Drop pattern):
    a proc whose STATEMENT SEQUENCE locks rows of the SAME table under
    DIFFERING parameter keysets — directly (UPDATE/DELETE) or via
    trigger-inherited writes — deadlocks against a concurrent instance of
    itself called with swapped arguments. Table-level wait-for graphs are
    structurally blind here (single table). Decidable from the ordered
    per-statement (table, keyset) sequence. Trigger key inheritance is an
    approximation (engine keys by the triggering row), declared."""
    entries = []          # (stmt_idx, table, frozenset(keys), provenance)
    idx = 0
    for nid, d in proc.cfg.nodes(data=True):
        if d["n"].kind != "stmt":
            continue
        f = proc.facts.get(nid)
        if not f:
            continue
        idx += 1
        keys = frozenset(f.get("lock_keys") or [])
        if not keys or not f["tables_written"]:
            continue
        head = f["sql"].lstrip()[:6].upper()
        for t in f["tables_written"]:
            if head.startswith(("UPDATE", "DELETE")):
                entries.append((idx, t, keys, "direct"))
            if schema is not None:
                for trg in (schema.triggers_on(t, "INSERT")
                            + schema.triggers_on(t, "UPDATE")
                            + schema.triggers_on(t, "DELETE")):
                    for w in trg.fn_writes:
                        entries.append((idx, w, keys, f"trigger:{trg.name}"))
    risks = []
    tables = {}
    for i, t, keys, prov in entries:
        tables.setdefault(t, []).append((i, keys, prov))
    for t, es in tables.items():
        for (i1, k1, p1), (i2, k2, p2) in (
                (a, b) for a in es for b in es if a[0] < b[0]):
            if k1 != k2:
                implicit = p1.startswith("trigger") or p2.startswith("trigger")
                risks.append({"type": "deadlock", "verdict": "RISK",
                              "subtype": "structural_implicit" if implicit else "structural",
                              "implicit_only": implicit,
                              "detail": (f"swap-instance hold-and-wait on '{t}': "
                                         f"stmt{i1} keys {sorted(k1)} then stmt{i2} keys "
                                         f"{sorted(k2)} (via {p1}, {p2}); concurrent "
                                         f"swapped-argument instances form a cycle")})
                break
        else:
            continue
    return risks
