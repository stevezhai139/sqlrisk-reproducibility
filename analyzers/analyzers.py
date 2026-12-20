"""analyzers.py — deterministic structural risk checks over the risk-IR.

100%% dialect-free: consumes Proc + normalized facts + the frontend's Dialect
hooks (loop-boundedness predicate). Verdicts and schema match the spike so
verify logic and downstream scoring port unchanged.

Checks (P1 scope = spike parity):
  recursive-CTE non-termination · cartesian blow-up · N+1 ·
  loop classification (bounded / DATA_DEPENDENT_UNKNOWN -> DEFER_LLM) ·
  cross-proc lock-order deadlock (wait-for cycle)
"""
from __future__ import annotations
import networkx as nx


def classify_loops(proc, dialect) -> list:
    findings = []
    g = proc.cfg
    cycle_nodes = {n for cyc in nx.simple_cycles(g) for n in cyc}
    for loop_id in proc.nodes_of_kind("while", "cursor_while"):
        if loop_id not in cycle_nodes:
            continue
        node = g.nodes[loop_id]["n"]
        body_sql = proc.body_sql_below(loop_id)
        if node.kind == "cursor_while":
            cls, why = "BOUNDED_CURSOR", "cursor/row loop terminates when rows exhausted"
        elif dialect.is_counter_bounded(node.sql, body_sql):
            cls, why = "BOUNDED_COUNTER", "loop counter compared to constant and advanced in body"
        else:
            cls, why = "DATA_DEPENDENT_UNKNOWN", (
                "exit depends on a data predicate updated in the body; "
                "boundedness NOT decidable from structure -> defer to LLM")
        findings.append({"node": loop_id, "loop": node.label(), "class": cls, "why": why})
    return findings


def analyze_proc(proc, dialect, loop_body_only=False) -> list:
    """Per-proc structural risks (deadlock is corpus-level, see deadlock_scan).
    loop_body_only (mode M): the row-by-row check looks at the statements of the
    loop only, not at every statement that follows the loop."""
    risks = []
    for nid, f in proc.facts.items():
        if f["recursive_cte"]:
            if f["cte_bounded"]:
                risks.append({"type": "recursive_cte", "verdict": "SAFE",
                              "detail": "recursive CTE has a bounding measure (col vs literal)"})
            else:
                risks.append({"type": "non_termination", "verdict": "RISK",
                              "subtype": "structural",
                              "detail": "recursive CTE self-references with NO bounding measure"})
        if f["cartesian"]:
            risks.append({"type": "cartesian_blowup", "verdict": "RISK",
                          "subtype": "structural",
                          "detail": f"join of {f['join_tables']} has no bridging predicate"})
        if f.get("cartesian_uncertain"):
            risks.append({"type": "cartesian_blowup", "verdict": "DEFER_LLM",
                          "subtype": "semantic",
                          "detail": (f"join of {f['join_tables']}: column-column "
                                     "predicates present but table attribution "
                                     "unresolved (bare columns)")})
    for lf in classify_loops(proc, dialect):
        if lf["class"] == "DATA_DEPENDENT_UNKNOWN":
            risks.append({"type": "non_termination", "verdict": "DEFER_LLM",
                          "subtype": "semantic", "detail": lf["why"], "loop": lf["loop"]})
    cursor_present = bool(proc.nodes_of_kind("cursor_while"))
    keyed = any(f["keyed_query"] for f in proc.facts.values())
    if cursor_present and keyed:
        risks.append({"type": "n_plus_1", "verdict": "RISK", "subtype": "structural",
                      "detail": "row-loop issues a per-row query keyed by the loop variable"})

    # AP6 missing-WHERE DML (per statement)
    for f in proc.facts.values():
        if f.get("unbounded_dml"):
            risks.append({"type": "missing_where_dml", "verdict": "RISK",
                          "subtype": "structural",
                          "detail": f"unbounded write: {f['sql'][:60]}"})

    # AP7 RBAR: any loop whose body performs DML per iteration
    import networkx as _nx
    for loop_id in proc.nodes_of_kind("while", "cursor_while"):
        body_writes = []
        for b in _nx.descendants(proc.cfg, loop_id):
            if loop_body_only and not _nx.has_path(proc.cfg, b, loop_id):
                continue
            bf = proc.facts.get(b)
            if bf and bf["tables_written"] and proc.cfg.nodes[b]["n"].kind == "stmt":
                body_writes += bf["tables_written"]
        if body_writes:
            risks.append({"type": "rbar", "verdict": "RISK", "subtype": "structural",
                          "detail": f"row-by-row DML inside loop (writes {sorted(set(body_writes))})"})
            break

    # AP8 cursor resource leak: opened but never closed (any path; v1 = count-based,
    # path-sensitivity declared limitation)
    opens, closes = set(), set()
    for f in proc.facts.values():
        opens.update(f.get("cursor_opens", []))
        closes.update(f.get("cursor_closes", []))
    leaked = opens - closes
    if leaked:
        risks.append({"type": "cursor_leak", "verdict": "RISK", "subtype": "structural",
                      "detail": f"cursor(s) opened but never closed: {sorted(leaked)}"})

    # AP4b N+1b: correlated subquery (per-row execution shape at SQL level)
    for f in proc.facts.values():
        if f.get("correlated_subquery"):
            risks.append({"type": "n_plus_1_correlated", "verdict": "RISK",
                          "subtype": "structural",
                          "detail": f["corr_detail"] or "correlated subquery"})
            break
    return risks


def deadlock_scan(procs) -> tuple:
    """Cross-proc wait-for graph from per-proc lock acquisition order."""
    wf = nx.DiGraph()
    for p in procs:
        for a, b in zip(p.locks_ordered, p.locks_ordered[1:]):
            wf.add_edge(a, b, proc=p.name)
    cycles = list(nx.simple_cycles(wf))
    return wf, cycles


def deadlock_risks_for(proc, wf, cycles) -> list:
    risks = []
    procs_on_edges = {d["proc"] for *_e, d in wf.edges(data=True)}
    for cyc in cycles:
        if proc.name in procs_on_edges and any(t in cyc for t in proc.locks_ordered):
            risks.append({"type": "deadlock", "verdict": "RISK", "subtype": "structural",
                          "detail": f"lock order {proc.locks_ordered} participates in "
                                    f"wait-for cycle {cyc}"})
    return risks
