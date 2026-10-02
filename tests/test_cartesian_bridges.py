"""Cartesian bridge detection vs real-world SQL style (SLEV FP dissection, 1 Sep 2026):
unqualified col-col predicates and range joins must not yield a hard RISK."""
import re
from frontend.common import stmt_facts

KEYED = re.compile(r"(?i)WHERE\s+\w+\s*=")


def facts(sql):
    return stmt_facts(sql, ["postgres"], KEYED)


def test_qualified_equijoin_clean():
    f = facts("SELECT * FROM a, b WHERE a.x = b.y")
    assert not f.get("cartesian") and not f.get("cartesian_uncertain")


def test_qualified_range_join_counts_as_bridge():
    f = facts("SELECT * FROM a, b WHERE a.x < b.y")
    assert not f.get("cartesian") and not f.get("cartesian_uncertain")


def test_unqualified_colcol_defers_not_risk():
    # TPC-C style: bare columns, parser cannot attribute tables
    f = facts("SELECT COUNT(DISTINCT s_i_id) FROM order_line, stock "
              "WHERE s_w_id = 1 AND s_i_id = ol_i_id")
    assert not f.get("cartesian")
    assert f.get("cartesian_uncertain")


def test_true_product_still_risk():
    f = facts("SELECT * FROM a, b WHERE a.x = 1 AND b.y = 2")
    assert f.get("cartesian")
