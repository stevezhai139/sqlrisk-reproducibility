"""P2 pillar-2 smoke — implicit cross-object layer.

The differentiator test: p7's deadlock cycle must be INVISIBLE to the
explicit-only scan and appear ONLY after FK_LOCK augmentation.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analyzers.implicit import (implicit_deadlock_risks,                 # noqa: E402
                                trigger_cascade_risks, deadlock_scan_implicit)
from frontend import schema_pg                                           # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = lambda f: os.path.join(HERE, "corpus_pg", "xobj", f)


def test_p7_fk_deadlock_invisible_to_explicit():
    schema, procs = schema_pg.load_case(C("p7_fk_implicit_deadlock.sql"))
    assert {"customers", "orders", "inventory"} <= schema.tables
    assert any(fk.child == "orders" and fk.parent == "customers" for fk in schema.fks)
    res = deadlock_scan_implicit(procs, schema)
    _, cyc_e = res["explicit"]
    _, cyc_a = res["augmented"]
    assert cyc_e == [], f"explicit scan must be blind here, got {cyc_e}"
    assert any({"customers", "inventory"} == set(c) for c in cyc_a), cyc_a
    risks, _ = implicit_deadlock_risks(procs, schema)
    flat = [r for rs in risks.values() for r in rs]
    assert any(r["implicit_only"] for r in flat)
    assert any("fk" in str(r["detail"]) for r in flat)


def test_p8_trigger_cascade_cycle():
    schema, procs = schema_pg.load_case(C("p8_trigger_cascade.sql"))
    assert len(schema.triggers) == 2
    trg = {t.name: t for t in schema.triggers}
    assert trg["trg_log"].fn_writes == ["audit_log"]
    assert trg["trg_mark"].fn_writes == ["accounts"]
    risks, tg = trigger_cascade_risks(schema)
    assert risks and any(set(r["cycle"]) == {"accounts", "audit_log"} for r in risks)
    # trigger functions must NOT appear as standalone procs
    assert [p.name for p in procs] == ["p8_touch_account"]


def test_p9_safe_control():
    schema, procs = schema_pg.load_case(C("p9_trigger_safe.sql"))
    risks, tg = trigger_cascade_risks(schema)
    assert risks == []
    res = deadlock_scan_implicit(procs, schema)
    assert res["augmented"][1] == []


def test_p14_key_update_cascade_double_implicit():
    """Field scenario: cycle needs BOTH implicit edge types
    (FK KEY SHARE on child-insert side + ON UPDATE CASCADE write on the
    identity-migration side). Explicit scan must be fully blind."""
    schema, procs = schema_pg.load_case(C("p14_key_update_cascade.sql"))
    fk = next(f for f in schema.fks if f.child == "teaching_log")
    assert fk.on_update == "CASCADE"
    res = deadlock_scan_implicit(procs, schema)
    assert res["explicit"][1] == [], res["explicit"][1]
    assert any({"personnel", "teaching_log"} == set(c) for c in res["augmented"][1])
    risks, r = implicit_deadlock_risks(procs, schema)
    flat = [x for rs in risks.values() for x in rs]
    assert any(x["implicit_only"] for x in flat)
    provs = str(r["provenance"])
    assert "cascade" in provs and "fk" in provs


def test_p15_adddrop_swap_instance():
    """Registration Add/Drop: single proc, single hot table (sections) via
    triggers — table-level scan blind; swap-instance check must flag with
    trigger provenance."""
    from analyzers.implicit import swap_instance_deadlock_risks
    schema, procs = schema_pg.load_case(C("p15_adddrop_trigger_deadlock.sql"))
    assert len(procs) == 1
    res = deadlock_scan_implicit(procs, schema)
    assert res["explicit"][1] == []
    assert res["augmented"][1] == []          # table-level augmented ALSO blind
    risks = swap_instance_deadlock_risks(procs[0], schema)
    assert any(r["type"] == "deadlock" and r["implicit_only"] for r in risks), risks
    assert any("sections" in r["detail"] for r in risks)
    # without schema (no trigger knowledge) -> silent
    assert swap_instance_deadlock_risks(procs[0], None) == []
