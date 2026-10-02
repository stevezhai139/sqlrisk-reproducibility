"""Real-world idioms surfaced by corpus_real/tpcc_pg (2026-09-01):
data-modifying CTEs, identifier case, SELECT...FOR UPDATE (incl. PL/pgSQL INTO)."""
from frontend.common import stmt_facts
from frontend.frontend_pg import Dialect
import re

KEYED = re.compile(r"(?i)WHERE\s+\w+\s*=")


def facts(sql):
    return stmt_facts(sql, ["postgres"], KEYED)


def test_cte_dml_registers_locks():
    f = facts("WITH del AS (DELETE FROM new_order WHERE no_o_id = 1 RETURNING no_o_id) "
              "INSERT INTO archive SELECT * FROM del")
    assert "new_order" in f["lock_targets"]
    assert "archive" in f["lock_targets"]
    assert "new_order" in f["tables_written"]


def test_cte_update_registers_locks():
    f = facts("WITH u AS (UPDATE order_line SET ol_delivery_d = now() "
              "WHERE ol_o_id = 5 RETURNING ol_amount) SELECT sum(ol_amount) FROM u")
    assert "order_line" in f["lock_targets"]


def test_lock_targets_case_normalized():
    f1 = facts("INSERT INTO ORDERS (o_id) VALUES (1)")
    f2 = facts("UPDATE orders SET o_carrier_id = 2 WHERE o_id = 1")
    assert f1["lock_targets"] == ["orders"]
    assert f2["lock_targets"] == ["orders"]


def test_select_for_update_plain():
    f = facts("SELECT d_next_o_id FROM district WHERE d_id = 3 FOR UPDATE")
    assert "district" in f["lock_targets"]


def test_select_into_for_update_plpgsql():
    # PL/pgSQL variable INTO breaks vanilla SQL parsers; lock must still register
    f = facts("SELECT d_next_o_id INTO no_d_next_o_id FROM district "
              "WHERE d_id = 3 AND d_w_id = 7 FOR UPDATE")
    assert "district" in f["lock_targets"]
