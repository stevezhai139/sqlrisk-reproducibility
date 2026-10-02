"""P2: four new analyzers — positive + safe-twin per check."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analyzers import analyze_proc                                  # noqa: E402
from frontend import frontend_pg                                    # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(HERE, "corpus_pg", "new_checks")


def risks_of(fname):
    procs = frontend_pg.load_file(os.path.join(D, fname))
    return {p.name: analyze_proc(p, frontend_pg.Dialect) for p in procs}


def _has(risks, typ):
    return any(r["type"] == typ and r["verdict"] == "RISK" for r in risks)


def test_missing_where():
    r = risks_of("p10_missing_where.sql")
    assert _has(r["p10_reset_flags"], "missing_where_dml")
    assert not _has(r["p10s_reset_flags_safe"], "missing_where_dml")


def test_rbar():
    r = risks_of("p11_rbar.sql")
    assert _has(r["p11_apply_fee_rbar"], "rbar")
    assert not any(x["verdict"] == "RISK" for x in r["p11s_apply_fee_set"])


def test_cursor_leak():
    r = risks_of("p12_cursor_leak.sql")
    assert _has(r["p12_scan_leak"], "cursor_leak")
    assert not _has(r["p12s_scan_closed"], "cursor_leak")


def test_correlated_subquery():
    r = risks_of("p13_correlated_subquery.sql")
    assert _has(r["p13_report_correlated"], "n_plus_1_correlated")
    assert not _has(r["p13s_report_join"], "n_plus_1_correlated")
