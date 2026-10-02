"""P1 smoke — both frontends must reproduce the spike's 7/7 on their corpus.

Ground truth = the -- RISK/SUBTYPE headers. Expected mapping (spike parity):
  structural risk -> RISK verdict of that type
  semantic non-termination -> DEFER_LLM
  control (none) -> recursive_cte SAFE + no RISK verdicts
Deadlock is corpus-level: wait-for cycle over {accounts, ledger}.
"""
import glob
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analyzers import analyze_proc, deadlock_scan               # noqa: E402
from analyzers.analyzers import deadlock_risks_for              # noqa: E402
from frontend import frontend_pg, frontend_tsql                 # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = [
    (frontend_tsql, os.path.join(HERE, "corpus")),
    (frontend_pg, os.path.join(HERE, "corpus_pg")),
]


P1_FILES = ["p1_recursive_cte_nonterm.sql", "p2_deadlock_order.sql",
            "p3_cartesian_blowup.sql", "p4_semantic_loop.sql",
            "p5_n_plus_1.sql", "p6_safe_recursive_cte.sql"]


def load_all(fe, corpus_dir):
    procs = []
    for fname in P1_FILES:
        procs += fe.load_file(os.path.join(corpus_dir, fname))
    return procs


@pytest.mark.parametrize("fe,corpus_dir", CASES, ids=["tsql", "plpgsql"])
def test_seven_of_seven(fe, corpus_dir):
    procs = load_all(fe, corpus_dir)
    assert len(procs) == 7, [p.name for p in procs]
    wf, cycles = deadlock_scan(procs)
    results = {}
    for p in procs:
        risks = analyze_proc(p, fe.Dialect) + deadlock_risks_for(p, wf, cycles)
        results[p.name.split(".")[-1]] = (p.meta, risks)

    # deadlock pair
    assert cycles and any({"accounts", "ledger"} == set(c) for c in cycles), cycles
    for nm in ("p2a_transfer_funds", "p2b_post_interest"):
        meta, risks = results[nm]
        assert any(r["type"] == "deadlock" and r["verdict"] == "RISK" for r in risks), (nm, risks)

    # recursive CTE unbounded
    meta, risks = results["p1_explode_hierarchy"]
    assert any(r["type"] == "non_termination" and r["verdict"] == "RISK"
               and r["subtype"] == "structural" for r in risks), risks

    # cartesian
    meta, risks = results["p3_build_pairs"]
    assert any(r["type"] == "cartesian_blowup" and r["verdict"] == "RISK" for r in risks), risks

    # semantic loop -> defer (non-termination must NOT be decided structurally;
    # co-occurring RBAR RISK is legitimate — risks co-occur, scoring is per-type)
    meta, risks = results["p4_drain_queue"]
    assert any(r["type"] == "non_termination" and r["verdict"] == "DEFER_LLM" for r in risks), risks
    assert not any(r["type"] == "non_termination" and r["verdict"] == "RISK" for r in risks), risks

    # N+1
    meta, risks = results["p5_email_customers"]
    assert any(r["type"] == "n_plus_1" and r["verdict"] == "RISK" for r in risks), risks

    # safe control: SAFE + zero RISK verdicts (the FP guard stays absolute)
    meta, risks = results["p6_explode_bom_safe"]
    assert any(r["type"] == "recursive_cte" and r["verdict"] == "SAFE" for r in risks), risks
    assert not any(r["verdict"] == "RISK" for r in risks), risks
