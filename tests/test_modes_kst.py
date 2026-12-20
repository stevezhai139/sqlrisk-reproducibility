"""Tests of the modes E, I and M (KST revision, December 2026).

Every case here is a toy about a library, written for these tests. None is a
copy of a registered case (p2, p7, p14, p15, h1, n1 to n6, HammerDB); each
docstring says how the structure differs. Every rule of M is tested in both
directions: the warning stays where it must and goes where it must.
"""
import csv
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from analyzers import modes                                     # noqa: E402
from analyzers.analyzers import analyze_proc                    # noqa: E402
from frontend import frontend_pg                                # noqa: E402
from frontend.lock_ops import LockSchema, statement_ops          # noqa: E402
from sanity_gate import collect_findings                         # noqa: E402

DDL = """
CREATE TABLE member (mid int PRIMARY KEY, card text UNIQUE, points int);
CREATE TABLE desk (did int PRIMARY KEY, queue int);
CREATE TABLE room (rid int PRIMARY KEY, seats int);
CREATE TABLE loan (lid serial PRIMARY KEY, mid int REFERENCES member(mid), days int);
CREATE TABLE badge (bno int, card text REFERENCES member(card) ON UPDATE CASCADE ON DELETE SET NULL, colour text);
CREATE TABLE visit (vno int PRIMARY KEY, rid int REFERENCES room(rid) ON DELETE CASCADE, note text);
"""


def proc(name, body, args="p int, q int"):
    return f"CREATE PROCEDURE {name}({args}) AS $$\nBEGIN\n{body}\nEND;\n$$ LANGUAGE plpgsql;\n"


def trigger(name, when, table, body):
    return (f"CREATE FUNCTION {name}_fn() RETURNS trigger AS $$\nBEGIN\n{body}\nRETURN NEW;\nEND;\n"
            f"$$ LANGUAGE plpgsql;\nCREATE TRIGGER {name} {when} ON {table} FOR EACH ROW "
            f"EXECUTE FUNCTION {name}_fn();\n")


@pytest.fixture
def run(tmp_path):
    """run(mode, bodies..., ddl=, extra=): one body means two calls of one procedure."""
    count = [0]

    def go(mode, *bodies, ddl=DDL, extra=""):
        count[0] += 1
        f = tmp_path / f"case{count[0]}.sql"
        f.write_text(ddl + extra + "".join(proc(f"c{i}", b) for i, b in enumerate(bodies)), encoding="utf-8")
        return modes.analyse_pair(str(f), "c0", f"c{len(bodies) - 1}", mode)
    return go


def verdict(report):
    return "RISK" if report["warned"] else "DEFER" if report["deferred_only"] else "-"


def locks(stmt, ddl=DDL, extra="", sure=True):
    """{(table, mode)} that M gives to one statement."""
    text = ddl + extra
    tmp = os.path.join(os.environ["PYTEST_KST_TMP"], "one.sql")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    schema = LockSchema(text, frontend_pg.load_file(tmp, True))
    ops, _ = statement_ops(stmt, schema)
    return {(t, m) for op in ops for t, m, _, note in modes.expand(op, schema) if not (sure and note)}


@pytest.fixture(autouse=True)
def _tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_KST_TMP", str(tmp_path))


# ---- the table of lock conflicts ---------------------------------------------
def test_conflict_table_is_table_13_3():
    """All 16 pairs, typed from PostgreSQL 16, Table 13.3. No procedure involved."""
    waits = {("KS", "FU"), ("SH", "NKU"), ("SH", "FU"), ("NKU", "SH"), ("NKU", "NKU"), ("NKU", "FU"),
             ("FU", "KS"), ("FU", "SH"), ("FU", "NKU"), ("FU", "FU")}
    schema = LockSchema(DDL, [])

    def lk(mode):
        return modes.Lock("member", mode, "statement", "", "n", 0, 0, None)
    for a in ("KS", "SH", "NKU", "FU"):
        for b in ("KS", "SH", "NKU", "FU"):
            assert modes.conflict(lk(a), lk(b), schema) == ((a, b) in waits), (a, b)


@pytest.mark.parametrize("member_stmt,expected", [
    ("UPDATE member SET points = points + 1 WHERE mid = p;", "-"),
    ("PERFORM 1 FROM member WHERE mid = p FOR SHARE;", "-"),
    ("PERFORM 1 FROM member WHERE mid = p FOR NO KEY UPDATE;", "-"),
    ("UPDATE member SET card = 'x' WHERE mid = p;", "RISK"),
    ("UPDATE member SET mid = q WHERE mid = p;", "RISK"),
    ("PERFORM 1 FROM member WHERE mid = p FOR UPDATE;", "RISK"),
    ("DELETE FROM member WHERE mid = p;", "RISK")])
def test_key_share_waits_only_for_a_key_change(run, member_stmt, expected):
    """The key-share lock is written with FOR KEY SHARE: no INSERT, no foreign
    key and no hidden lock is involved, unlike p7 and n2."""
    first = "PERFORM 1 FROM member WHERE mid = p FOR KEY SHARE;\nUPDATE desk SET queue = 0 WHERE did = q;"
    second = "UPDATE desk SET queue = 1 WHERE did = q;\n" + member_stmt
    assert verdict(run("M", first, second)) == expected


def test_share_waits_for_no_key_update(run):
    """As above with FOR SHARE, the mode beside key-share: here a non-key update waits."""
    first = "PERFORM 1 FROM member WHERE mid = p FOR SHARE;\nUPDATE desk SET queue = 0 WHERE did = q;"
    second = "UPDATE desk SET queue = 1 WHERE did = q;\nUPDATE member SET points = 0 WHERE mid = p;"
    assert verdict(run("M", first, second)) == "RISK"
    assert verdict(run("M", first, second.replace("UPDATE member SET points = 0 WHERE mid = p;",
                                                  "PERFORM 1 FROM member WHERE mid = p FOR SHARE;"))) == "-"


# ---- kind of statement: foreign keys --------------------------------------------
def test_foreign_key_check_only_when_the_child_column_changes():
    """Single statements, no pair of procedures."""
    assert locks("INSERT INTO loan (mid, days) VALUES (p, 1)") == {("loan", "INS"), ("member", "KS")}
    assert locks("UPDATE loan SET mid = q WHERE lid = p") == {("loan", "NKU"), ("member", "KS")}
    assert locks("UPDATE loan SET days = 2 WHERE lid = p") == {("loan", "NKU")}
    assert locks("UPDATE loan SET mid = mid, days = 2 WHERE lid = p") == {("loan", "NKU")}
    assert locks("DELETE FROM loan WHERE lid = p") == {("loan", "FU")}
    assert locks("SELECT 1 FROM loan WHERE lid = p FOR UPDATE") == {("loan", "FU")}


def test_on_conflict_and_of():
    """DO UPDATE also updates the old row, and OF names the only table that is locked."""
    stmt = "INSERT INTO loan (lid, mid) VALUES (p, q) ON CONFLICT (lid) DO {}"
    assert locks(stmt.format("UPDATE SET days = 8")) == {("loan", "INS"), ("loan", "NKU"), ("member", "KS")}
    assert locks(stmt.format("NOTHING")) == {("loan", "INS"), ("member", "KS")}
    join = "SELECT 1 FROM loan l JOIN member m ON m.mid = l.mid WHERE l.lid = p FOR UPDATE"
    assert locks(join + " OF l") == {("loan", "FU")}
    assert locks(join) == {("loan", "FU"), ("member", "FU")}


def test_foreign_key_of_two_columns():
    """A key of two columns with ALTER TABLE, which the accepted version does not read."""
    ddl = ("CREATE TABLE shelf (hall int, nr int, size int, PRIMARY KEY (hall, nr));\n"
           "CREATE TABLE book (isbn text PRIMARY KEY, hall int, nr int, title text);\n"
           "ALTER TABLE ONLY book ADD CONSTRAINT fk FOREIGN KEY (hall, nr) REFERENCES shelf ON UPDATE CASCADE;\n")
    assert ("shelf", "KS") in locks("UPDATE book SET nr = 4 WHERE isbn = p", ddl)
    assert locks("UPDATE book SET title = 'x' WHERE isbn = p", ddl) == {("book", "NKU")}
    assert locks("UPDATE shelf SET nr = 4 WHERE hall = p", ddl) == {("shelf", "FU"), ("book", "NKU")}
    assert locks("UPDATE shelf SET size = 4 WHERE hall = p", ddl) == {("shelf", "NKU")}


def test_child_update_in_a_pair(run):
    """The child is updated after another table, and the parent is locked by a
    cascade from nowhere else; n3 starts with the child and deletes the parent."""
    other = "PERFORM 1 FROM member WHERE mid = p FOR UPDATE;\nUPDATE desk SET queue = 1 WHERE did = q;"
    moved = "UPDATE desk SET queue = 0 WHERE did = q;\nUPDATE loan SET mid = p WHERE lid = q;"
    stays = "UPDATE desk SET queue = 0 WHERE did = q;\nUPDATE loan SET days = 3 WHERE lid = q;"
    assert verdict(run("M", moved, other)) == "RISK"
    assert verdict(run("M", stays, other)) == "-"
    assert verdict(run("I", stays, other)) == "RISK"           # the accepted version adds the parent
    assert verdict(run("E", moved, other)) == "-"              # the lock is not in the text


# ---- kind of statement: cascades ---------------------------------------------------
def test_cascade_only_for_its_own_action_and_for_a_key():
    """The referenced key is UNIQUE, not the primary key, and DELETE has another
    action; p14 and n6 use a primary key with one action."""
    assert locks("UPDATE member SET card = 'n' WHERE mid = p") == {("member", "FU"), ("badge", "NKU")}
    assert locks("UPDATE member SET points = 1 WHERE mid = p") == {("member", "NKU")}
    assert locks("UPDATE member SET card = card WHERE mid = p") == {("member", "NKU")}
    assert locks("UPDATE member SET mid = q WHERE mid = p") == {("member", "FU")}
    assert locks("DELETE FROM room WHERE rid = p") == {("room", "FU"), ("visit", "FU")}
    assert locks("UPDATE room SET rid = q WHERE rid = p") == {("room", "FU")}


def test_uncounted_actions_are_deferred_not_dropped(run):
    """SET NULL and the check of NO ACTION: M does not count them and says DEFER."""
    assert ("badge", "NKU") in locks("DELETE FROM member WHERE mid = p", sure=False)
    assert ("loan", "KS") in locks("DELETE FROM member WHERE mid = p", sure=False)
    assert locks("DELETE FROM member WHERE mid = p") == {("member", "FU")}
    r = run("M", "DELETE FROM member WHERE mid = p;",
            "DELETE FROM loan WHERE mid = p;\nDELETE FROM member WHERE mid = p;")
    assert verdict(r) == "DEFER" and modes.CHECKED in json.dumps(r["deferred"])


def test_set_default_is_a_change_of_the_child():
    """SET DEFAULT updates the child rows like SET NULL; it is not a mere check."""
    extra = "CREATE TABLE tag (tno int, rid int DEFAULT 1 REFERENCES room(rid) ON DELETE SET DEFAULT);\n"
    assert {m for t, m in locks("DELETE FROM room WHERE rid = p", extra=extra, sure=False) if t == "tag"} == {"NKU"}
    assert "tag" not in {t for t, _ in locks("DELETE FROM room WHERE rid = p", extra=extra)}


def test_the_check_does_not_wait_for_a_new_row(run):
    """NO ACTION against an INSERT of the other client: the check cannot see that row."""
    r = run("M", "DELETE FROM member WHERE mid = p;",
            "INSERT INTO loan (mid) VALUES (q);\nUPDATE member SET points = 1 WHERE mid = p;")
    assert verdict(r) == "-"


# ---- kind of statement: triggers ----------------------------------------------------
def test_trigger_only_for_its_event_and_columns():
    """One trigger on UPDATE OF one column; p15 has INSERT and DELETE triggers."""
    t = trigger("moved", "AFTER UPDATE OF rid, note OR DELETE", "visit", "UPDATE desk SET queue = 1 WHERE did = 1;")
    assert ("desk", "NKU") in locks("UPDATE visit SET note = 'x' WHERE vno = p", extra=t)
    assert ("desk", "NKU") in locks("DELETE FROM visit WHERE vno = p", extra=t)
    assert ("desk", "NKU") not in locks("UPDATE visit SET vno = q WHERE vno = p", extra=t, sure=False)
    assert ("desk", "NKU") not in locks("INSERT INTO visit (vno) VALUES (p)", extra=t, sure=False)


def test_trigger_edge_in_a_table_cycle(run):
    """A trigger closes a cycle over two tables; in p15 it repeats one table."""
    t = trigger("count", "AFTER INSERT", "visit", "UPDATE desk SET queue = queue + 1 WHERE did = 1;")
    a, b = "INSERT INTO visit (vno) VALUES (p);", "UPDATE desk SET queue = 0 WHERE did = q;\n"
    assert verdict(run("M", a, b + "DELETE FROM visit WHERE vno = p;", extra=t)) == "RISK"
    other = t.replace("AFTER INSERT", "AFTER UPDATE")
    assert verdict(run("M", a, b + "DELETE FROM visit WHERE vno = p;", extra=other)) == "-"
    assert verdict(run("I", a, b + "DELETE FROM visit WHERE vno = p;", extra=other)) == "RISK"


def test_missing_trigger_body_is_deferred(run):
    """The trigger calls a function that the file does not contain."""
    extra = "CREATE TRIGGER far AFTER INSERT ON room FOR EACH ROW EXECUTE FUNCTION elsewhere();\n"
    r = run("M", "UPDATE desk SET queue = 1 WHERE did = p;", "UPDATE room SET seats = 1 WHERE rid = p;", extra=extra)
    assert verdict(r) == "DEFER"


@pytest.mark.parametrize("body,expected", [
    ("UPDATE desk SET queue = 1 WHERE did = 1;", "-"),
    ("EXECUTE 'UPDATE ' || TG_ARGV[0];", "DEFER"),
    ("CASE NEW.seats WHEN 1 THEN\nNULL;\nEND CASE;\nUPDATE desk SET queue = 1 WHERE did = 1;", "DEFER")])
def test_unread_text_of_a_trigger_body_is_deferred(run, body, expected):
    """Dynamic SQL and a CASE statement inside a trigger function, not a procedure."""
    t = trigger("odd", "AFTER UPDATE", "room", body)
    r = run("M", "UPDATE member SET points = 1 WHERE mid = p;", "UPDATE room SET seats = 1 WHERE rid = p;", extra=t)
    assert verdict(r) == expected


def test_before_trigger_can_change_the_key():
    """NEW.card := ... in a BEFORE trigger makes a harmless UPDATE a key change."""
    t = trigger("fix", "BEFORE UPDATE", "member", "NEW.card := upper(NEW.card);")
    assert ("member", "FU") in locks("UPDATE member SET points = 1 WHERE mid = p", extra=t)
    t = trigger("fix", "BEFORE UPDATE", "member", "NEW.points := 0;")
    assert ("member", "NKU") in locks("UPDATE member SET points = 1 WHERE mid = p", extra=t)


def test_before_trigger_order_is_deferred(run):
    """The trigger may write desk before the row of visit exists."""
    t = trigger("early", "BEFORE INSERT", "visit", "UPDATE desk SET queue = 1 WHERE did = 1;")
    r = run("M", "INSERT INTO visit (vno) VALUES (p);",
            "DELETE FROM visit WHERE vno = p;\nUPDATE desk SET queue = 1 WHERE did = q;", extra=t)
    assert verdict(r) == "DEFER" and modes.BEFORE in json.dumps(r["deferred"])
    r = run("M", "INSERT INTO visit (vno) VALUES (p);",
            "DELETE FROM visit WHERE vno = p;\nUPDATE desk SET queue = 1 WHERE did = q;",
            extra=t.replace("BEFORE INSERT", "AFTER INSERT"))
    assert verdict(r) == "-"


def test_second_level_is_deferred(run):
    """A cascade deletes visits and a trigger on visit writes desk: two levels."""
    t = trigger("gone", "AFTER DELETE", "visit", "UPDATE desk SET queue = 1 WHERE did = 1;")
    r = run("M", "DELETE FROM room WHERE rid = p;",
            "UPDATE desk SET queue = 1 WHERE did = q;\nUPDATE room SET seats = 1 WHERE rid = p;", extra=t)
    assert verdict(r) == "DEFER" and modes.LATER in json.dumps(r["deferred"])


# ---- COMMIT and ROLLBACK ---------------------------------------------------------------
BACK = "UPDATE room SET seats = 1 WHERE rid = p;\nUPDATE desk SET queue = 1 WHERE did = p;"


@pytest.mark.parametrize("middle,expected", [
    ("IF p > 1 THEN\nCOMMIT;\nELSE\nROLLBACK;\nEND IF;", "-"),
    ("IF p > 1 THEN\nCOMMIT;\nEND IF;", "RISK"),
    ("IF p > 1 THEN\nCOMMIT;\nELSIF p > 0 THEN\nCOMMIT;\nEND IF;", "RISK"),
    ("WHILE p > 1 LOOP\nCOMMIT;\nEND LOOP;", "RISK"),
    ("BEGIN\nCOMMIT;\nEND;", "-"),
    ("COMMIT AND CHAIN;", "-"),
    ("BEGIN\np := 1;\nEXCEPTION WHEN others THEN\nRAISE NOTICE 'x';\nROLLBACK;\nEND;", "RISK")])
def test_commit_must_lie_on_every_path(run, middle, expected):
    """COMMIT inside branches, loops, blocks and handlers; n5 has one COMMIT in
    a straight line."""
    first = f"UPDATE desk SET queue = 0 WHERE did = p;\n{middle}\nUPDATE room SET seats = 0 WHERE rid = p;"
    assert verdict(run("M", first, BACK)) == expected
    assert verdict(run("I", first, BACK)) == "RISK"


def test_deadlock_between_two_transactions_of_one_procedure(run):
    """One procedure, called by both clients: its two transactions have opposite
    orders. h1 needs a second procedure."""
    body = ("DELETE FROM desk WHERE did = p;\nDELETE FROM room WHERE rid = p;\n{}\n"
            "UPDATE room SET seats = 0 WHERE rid = q;\nUPDATE desk SET queue = 0 WHERE did = q;")
    r = run("M", body.format("COMMIT;"))
    assert verdict(r) == "RISK" and len(r["cycles"]) == 1
    assert {e["procedure"] for e in r["cycles"][0]} == {"c0"}
    assert r["swaps"] == []
    assert not run("I", body.format("COMMIT;"))["cycles"]


def test_commit_also_splits_the_swap_check(run):
    """Two rows of one table; p15 has no COMMIT, and n5 has two tables."""
    a, b = "UPDATE desk SET queue = 0 WHERE did = p;\n", "UPDATE desk SET queue = 0 WHERE did = q;"
    assert verdict(run("M", a + b)) == "RISK"
    assert verdict(run("M", a + "ROLLBACK;\n" + b)) == "-"
    assert verdict(run("I", a + "ROLLBACK;\n" + b)) == "RISK"


# ---- branches, jumps, loops ---------------------------------------------------------------
def test_branches_are_alternatives(run):
    """Both orders of an IF, and an ELSIF, against a procedure with both tables."""
    one, two = "UPDATE desk SET queue = 0 WHERE did = p;\n", "UPDATE room SET seats = 0 WHERE rid = p;\n"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}ELSE\n{two}END IF;", BACK)) == "-"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}ELSIF p > 0 THEN\n{two}END IF;", BACK)) == "-"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}END IF;\nIF q > 1 THEN\n{two}END IF;", BACK)) == "RISK"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}{two}ELSE\np := 1;\nEND IF;", BACK)) == "RISK"
    assert verdict(run("I", f"IF p > 1 THEN\n{one}ELSE\n{two}END IF;", BACK)) == "RISK"


@pytest.mark.parametrize("word", ["ELSIF", "ELSEIF"])
def test_both_spellings_of_elsif(run, word):
    """The branch without COMMIT keeps the lock; with a COMMIT in all three it does not."""
    body = ("UPDATE desk SET queue = 0 WHERE did = p;\nIF p > 1 THEN\nCOMMIT;\n" + word + " p > 0 THEN\n{}\n"
            "ELSE\nCOMMIT;\nEND IF;\nUPDATE room SET seats = 0 WHERE rid = p;")
    assert verdict(run("M", body.format("q := 1;"), BACK)) == "RISK"
    assert verdict(run("M", body.format("COMMIT;"), BACK)) == "-"


@pytest.mark.parametrize("word", ["ELSIF", "ELSEIF"])
def test_lock_in_the_condition_of_elsif(run, word):
    """The condition locks desk. It is read before its own branch, before a later
    branch and before the way round, but not before the first branch."""
    cond, two = "EXISTS (SELECT 1 FROM desk WHERE did = p FOR UPDATE)", "UPDATE room SET seats = 0 WHERE rid = p;\n"
    body = "IF p > 5 THEN\n{}" + word + " " + cond + " THEN\n{}" + word + " p > 3 THEN\n{}END IF;\n{}"
    for where, expected in enumerate(["-", "RISK", "RISK", "RISK"]):
        parts = [two if i == where else "" if i == 3 else "q := 1;\n" for i in range(4)]
        assert verdict(run("M", body.format(*parts), BACK)) == expected, where


def test_branches_in_the_swap_check(run):
    """Different rows in the two branches, so the names in WHERE differ too."""
    one, two = "UPDATE desk SET queue = 0 WHERE did = p;\n", "UPDATE desk SET queue = 0 WHERE did = q;\n"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}ELSE\n{two}END IF;")) == "-"
    assert verdict(run("M", f"IF p > 1 THEN\n{one}END IF;\n{two}")) == "RISK"


@pytest.mark.parametrize("jump", ["EXIT WHEN p > 1;", "CONTINUE WHEN p > 1;", "IF p > 1 THEN\nEXIT;\nEND IF;"])
def test_a_jump_can_pass_the_commit(run, jump):
    """The COMMIT at the end of the loop body does not protect the way out."""
    body = ("WHILE p > 0 LOOP\nUPDATE desk SET queue = 0 WHERE did = p;\n{}COMMIT;\nEND LOOP;\n"
            "UPDATE room SET seats = 0 WHERE rid = p;")
    assert verdict(run("M", body.format(jump + "\n"), BACK)) == "RISK"
    assert verdict(run("M", body.format(""), BACK)) == "-"


def test_continue_starts_the_next_pass(run):
    """Opposite order only between two passes, and only CONTINUE avoids the COMMIT."""
    loop = ("FOR i IN 1 .. 3 LOOP\nUPDATE room SET seats = 0 WHERE rid = 1;\n"
            "UPDATE desk SET queue = 0 WHERE did = 1;\n{}COMMIT;\nEND LOOP;")
    r = run("M", loop.format("CONTINUE WHEN p > 1;\n"), BACK)
    assert verdict(r) == "DEFER" and modes.LOOP in json.dumps(r["deferred"])
    assert verdict(run("M", loop.format(""), BACK)) == "-"


def test_exit_with_a_name_can_leave_every_loop(run):
    """The parser does not read <<far>> (that alone is a DEFER), so the first toy
    leaves it out: an EXIT with a name passes both COMMITs, a plain EXIT only one."""
    body = ("{}WHILE p > 0 LOOP\nWHILE q > 0 LOOP\nUPDATE desk SET queue = 0 WHERE did = p;\nEXIT {}WHEN p > 1;\n"
            "COMMIT;\nEND LOOP;\nCOMMIT;\nEND LOOP;\nUPDATE room SET seats = 0 WHERE rid = p;")
    assert verdict(run("M", body.format("", "far "), BACK)) == "RISK"
    assert verdict(run("M", body.format("", ""), BACK)) == "-"
    assert verdict(run("M", body.format("<<far>>\n", "far "), BACK)) == "DEFER"


def test_second_pass_of_a_loop_is_deferred(run):
    """Opposite order only between two passes: DEFER, and silent with a COMMIT."""
    loop = ("FOR i IN 1 .. 3 LOOP\nUPDATE room SET seats = 0 WHERE rid = 1;\n"
            "UPDATE desk SET queue = 0 WHERE did = 1;\n{}END LOOP;")
    r = run("M", loop.format(""), BACK)
    assert verdict(r) == "DEFER" and modes.LOOP in json.dumps(r["deferred"])
    assert verdict(run("M", loop.format("COMMIT;\n"), BACK)) == "-"


def test_handler_starts_where_the_block_started(run):
    """An error gives back the locks of the block; locks before the block stay."""
    body = "{}BEGIN\n{}p := 1 / q;\nEXCEPTION WHEN others THEN\nUPDATE room SET seats = 0 WHERE rid = p;\nEND;"
    lock = "UPDATE desk SET queue = 0 WHERE did = p;\n"
    assert verdict(run("M", body.format("", lock), BACK)) == "-"
    assert verdict(run("M", body.format(lock, ""), BACK)) == "RISK"


# ---- first request, stronger request ------------------------------------------------------
def test_repeated_request(run):
    """desk, room, desk again: the second request for desk counts only if it is
    stronger than the first; otherwise M says DEFER."""
    body = "PERFORM 1 FROM desk WHERE did = p FOR {};\nUPDATE room SET seats = 0 WHERE rid = p;\nDELETE FROM desk WHERE did = p;"
    other = "PERFORM 1 FROM desk WHERE did = p FOR KEY SHARE;\nUPDATE room SET seats = 1 WHERE rid = p;"
    weak = run("M", body.format("KEY SHARE"), other)
    assert verdict(weak) == "RISK"
    strong = run("M", body.format("UPDATE"), other)
    assert verdict(strong) == "DEFER" and modes.AGAIN in json.dumps(strong["deferred"])


def test_repeated_request_behind_a_branch(run):
    """The first lock on desk is taken in one branch only, so the second counts."""
    body = ("IF p > 1 THEN\nUPDATE desk SET queue = 0 WHERE did = p;\nEND IF;\n"
            "UPDATE room SET seats = 0 WHERE rid = p;\nUPDATE desk SET queue = 0 WHERE did = p;")
    other = "UPDATE desk SET queue = 0 WHERE did = p;\nUPDATE room SET seats = 0 WHERE rid = p;"
    assert verdict(run("M", body, other)) == "RISK"


def test_request_after_a_new_row_of_the_same_table(run):
    """desk is first locked by an INSERT, the strongest case, so the later UPDATE is a repeat."""
    body = ("INSERT INTO desk (did) VALUES (p);\nUPDATE room SET seats = 0 WHERE rid = p;\n"
            "UPDATE desk SET queue = 0 WHERE did = p;")
    r = run("M", body, "UPDATE desk SET queue = 0 WHERE did = p;\nUPDATE room SET seats = 0 WHERE rid = p;")
    assert verdict(r) == "DEFER" and modes.AGAIN in json.dumps(r["deferred"])


def test_an_undecided_lock_does_not_hide_a_request(run):
    """SET NULL may lock badge first, but M is not sure of it: the UPDATE of badge counts."""
    body = ("DELETE FROM member WHERE mid = p;\nUPDATE room SET seats = 0 WHERE rid = p;\n"
            "UPDATE badge SET colour = 'x' WHERE bno = p;")
    assert verdict(run("M", body, "UPDATE badge SET colour = 'y' WHERE bno = p;\nUPDATE room SET seats = 0 WHERE rid = p;")) == "RISK"


def test_a_sure_order_replaces_an_undecided_one(run):
    """desk before room comes first between two passes of a loop and then in plain text."""
    body = ("FOR i IN 1 .. 3 LOOP\nUPDATE room SET seats = 0 WHERE rid = 1;\nUPDATE desk SET queue = 0 WHERE did = 1;\n"
            "END LOOP;\nCOMMIT;\nUPDATE desk SET queue = 0 WHERE did = p;\nUPDATE room SET seats = 0 WHERE rid = p;")
    assert verdict(run("M", body, BACK)) == "RISK"


# ---- lock upgrades: both calls hold a weak lock on one row and ask for a stronger one ---------
CHILD = "INSERT INTO loan (mid) VALUES (p);\n"


@pytest.mark.parametrize("body,expected", [
    ("PERFORM 1 FROM desk WHERE did = p FOR SHARE;\nUPDATE desk SET queue = 1 WHERE did = p;", "DEFER"),
    ("PERFORM 1 FROM desk WHERE did = 1 FOR SHARE;\nUPDATE desk SET queue = 1 WHERE did = 1;", "DEFER"),
    ("PERFORM 1 FROM desk WHERE did = p FOR SHARE;\nCOMMIT;\nUPDATE desk SET queue = 1 WHERE did = p;", "-"),
    ("PERFORM 1 FROM desk WHERE did = p FOR KEY SHARE;\nUPDATE desk SET queue = 1 WHERE did = p;", "-"),
    ("UPDATE desk SET queue = 1 WHERE did = p;\nDELETE FROM desk WHERE did = p;", "-"),
    (CHILD + "PERFORM 1 FROM member WHERE mid = p FOR UPDATE;", "DEFER"),
    (CHILD + "UPDATE member SET points = 1 WHERE mid = p;", "-"),
    ("PERFORM 1 FROM desk WHERE did = p FOR UPDATE;\nPERFORM 1 FROM desk WHERE did = p FOR SHARE;\n"
     "UPDATE desk SET queue = 1 WHERE did = p;", "-"),
    ("PERFORM 1 FROM desk WHERE did = q FOR UPDATE;\nPERFORM 1 FROM desk WHERE did = p FOR SHARE;\n"
     "UPDATE desk SET queue = 1 WHERE did = p;", "DEFER")])
def test_upgrade_by_two_calls_of_one_procedure(run, body, expected):
    """One row of one table, so neither a table cycle nor two rows in opposite
    orders. Silent when the two requests fit together, when a COMMIT lies
    between, when the two calls cannot both hold the first lock, and when the
    strong lock on the same row comes first."""
    r = run("M", body)
    assert verdict(r) == expected
    assert (modes.UPGRADE in json.dumps(r["deferred"])) == (expected == "DEFER")


def test_upgrade_by_two_different_procedures(run):
    """Both must upgrade, and each request must wait for the lock of the other."""
    strong = "PERFORM 1 FROM member WHERE mid = p FOR UPDATE;"
    share = "PERFORM 1 FROM member WHERE mid = p FOR {};\n"
    r = run("M", CHILD + strong, share.format("KEY SHARE") + strong)
    assert verdict(r) == "DEFER"
    assert [e["procedure"] for e in r["deferred"][0]] == ["c0", "c1"]
    weaker = share.format("SHARE") + "UPDATE member SET points = 1 WHERE mid = p;"
    assert verdict(run("M", share.format("SHARE") + strong, weaker)) == "DEFER"
    assert verdict(run("M", CHILD + strong, weaker)) == "-"
    assert verdict(run("M", CHILD + strong, CHILD)) == "-"
    assert verdict(run("M", CHILD + strong, strong)) == "-"
    assert verdict(run("M", CHILD + strong, CHILD + "UPDATE member SET points = 1 WHERE mid = p;")) == "-"


def test_upgrade_between_two_passes_of_a_loop(run):
    """The strong lock stands first in the text but comes in another pass."""
    one = "FOR i IN 1 .. 3 LOOP\nIF i > 1 THEN\nPERFORM 1 FROM desk WHERE did = p FOR UPDATE;\nELSE\n" \
          "PERFORM 1 FROM desk WHERE did = p FOR KEY SHARE;\nEND IF;\n{}END LOOP;"
    two = "PERFORM 1 FROM desk WHERE did = p FOR KEY SHARE;\nDELETE FROM desk WHERE did = p;"
    r = run("M", one.format(""), two)
    assert verdict(r) == "DEFER" and modes.LOOP in json.dumps(r["deferred"])
    assert verdict(run("M", one.format("COMMIT;\n"), two)) == "-"


# ---- keys of the swap check -------------------------------------------------------------------
def test_swap_keys_come_from_where_not_from_set(run):
    """Two updates in a row of one desk, without any branch or trigger."""
    body = "UPDATE desk SET queue = {} WHERE did = p;\nUPDATE desk SET queue = {} WHERE did = {};"
    assert verdict(run("M", body.format("p", "q", "p"))) == "-"
    assert verdict(run("I", body.format("p", "q", "p"))) == "RISK"
    assert verdict(run("M", body.format("1", "1", "q"))) == "RISK"


def test_swap_keys_inside_a_function_call(run):
    """The accepted version reads 'lower' as the key of both statements."""
    body = "UPDATE member SET points = 1 WHERE card = lower(p);\nUPDATE member SET points = 1 WHERE card = lower(q);"
    assert verdict(run("M", body)) == "RISK"
    assert verdict(run("I", body)) == "-"


def test_swap_keys_from_values_through_a_trigger(run):
    """Both statements are INSERTs and one trigger writes; p15 drops and adds."""
    t = trigger("seat", "AFTER INSERT", "loan", "UPDATE desk SET queue = queue + 1 WHERE did = NEW.days;")
    body = "INSERT INTO loan (days) VALUES (p);\nINSERT INTO loan (days) VALUES ({});"
    assert verdict(run("M", body.format("q"), extra=t)) == "RISK"
    same = run("M", body.format("p"), extra=t)
    assert not same["warned"] and modes.ROWS not in json.dumps(same["deferred"])


def test_swap_with_compatible_modes(run):
    """Two rows of one table with FOR KEY SHARE never wait for each other, and a
    trigger that only adds rows to a table without a unique key does not either."""
    body = "PERFORM 1 FROM desk WHERE did = p FOR KEY SHARE;\nPERFORM 1 FROM desk WHERE did = q FOR KEY SHARE;"
    assert verdict(run("M", body)) == "-"
    log = trigger("note", "AFTER UPDATE", "desk", "INSERT INTO diary (what) VALUES ('x');")
    body = "UPDATE desk SET queue = 1 WHERE did = p;\nCOMMIT;\nUPDATE desk SET queue = 1 WHERE did = q;"
    two = "INSERT INTO diary (what) VALUES (p);\nINSERT INTO diary (what) VALUES (q);"
    assert verdict(run("M", two, extra="CREATE TABLE diary (what text);\n" + log)) == "-"
    assert verdict(run("M", two, extra="CREATE TABLE diary (what text UNIQUE);\n" + log)) == "DEFER"
    assert verdict(run("M", body, extra="CREATE TABLE diary (what text);\n" + log)) == "-"


def test_swap_with_rows_that_cannot_be_compared(run):
    """No WHERE, a range, and constants."""
    b = "UPDATE desk SET queue = 1 WHERE did = q;"
    assert verdict(run("M", "UPDATE desk SET queue = 0;\n" + b)) == "DEFER"
    assert verdict(run("M", "UPDATE desk SET queue = 0 WHERE queue > 5;\n" + b)) == "DEFER"
    assert verdict(run("M", "UPDATE desk SET queue = 0 WHERE did = 1;\nUPDATE desk SET queue = 0 WHERE did = 2;")) == "-"
    assert verdict(run("M", "UPDATE desk SET queue = 0 WHERE did = 1;\n" + b)) == "-"
    assert verdict(run("M", "PERFORM 1 FROM desk WHERE did = p FOR UPDATE;\n" + b)) == "DEFER"


def test_swap_of_one_procedure_is_not_a_warning_for_a_pair(run):
    """Only the second procedure locks two rows of one table. Two calls of it can
    wait for each other, but here the other client calls the first procedure."""
    rows = "UPDATE desk SET queue = 1 WHERE did = p;\nUPDATE desk SET queue = 1 WHERE did = q;"
    for mode in "EIM":
        r = run(mode, "UPDATE room SET seats = 1 WHERE rid = p;", rows)
        assert verdict(r) == "-" and r["swaps"] == [] and len(r["swaps_of_one_procedure"]) == 1
        alone = run(mode, rows)
        assert verdict(alone) == "RISK" and len(alone["swaps"]) == 1 and alone["swaps_of_one_procedure"] == []


def test_new_rows_meet_in_an_exclusion_constraint(run):
    """Two new rows can also wait for each other without a unique key."""
    two = "INSERT INTO slot (span) VALUES (p);\nINSERT INTO slot (span) VALUES (q);"
    assert verdict(run("M", two, extra="CREATE TABLE slot (span int);\n")) == "-"
    assert verdict(run("M", two, extra="CREATE TABLE slot (span int, EXCLUDE USING gist (span WITH =));\n")) == "DEFER"


# ---- what M cannot read ---------------------------------------------------------------------------
def test_returning_into_is_parsed():
    """Two targets after RETURNING: the columns of SET are still known."""
    assert locks("UPDATE loan SET days = 2 WHERE lid = p RETURNING days, mid INTO STRICT v, w") == {("loan", "NKU")}
    assert locks("INSERT INTO loan (mid) VALUES (p) RETURNING lid, days INTO v, w[1]") == {("loan", "INS"), ("member", "KS")}


@pytest.mark.parametrize("stmt,expected", [
    ("UPDATE desk SET queue = desk.queue + x.n FROM UNNEST(ids, ns) AS x(i, n) WHERE desk.did = x.i AND did = ANY(ids);",
     {("desk", "NKU")}),
    ("WITH u AS (UPDATE loan SET days = (CASE WHEN days < (x.n + 1) THEN days + 9 ELSE days END) - x.n "
     "FROM UNNEST(ids, ns) AS x (i, n) WHERE loan.lid = x.i RETURNING loan.days AS d, (x.n * (1 + p)) amount) "
     "SELECT array_agg ( d ), array_agg ( amount ) FROM u INTO ds, amounts;", {("loan", "NKU")}),
    ("WITH g AS (DELETE FROM loan AS gone USING UNNEST(ids) AS x WHERE mid = x AND gone.lid = (SELECT min(s.lid) "
     "FROM loan AS s WHERE mid = x) RETURNING gone.lid, gone.mid) SELECT array_agg(lid), array_agg(mid) FROM g INTO a, b;",
     {("loan", "FU")}),
    ("INSERT INTO LOAN (lid, mid, days) SELECT x.i, x.m, p FROM UNNEST(ids, ms) AS x( i, m);",
     {("loan", "INS"), ("member", "KS")}),
    ("UPDATE member SET points = v - p, mail = substr((p || ' ' || to_char(p, '99.9') || ' | ') || mail, 1, 50) "
     "WHERE mid = p RETURNING points, mail INTO v, w;", {("member", "NKU")})])
def test_constructs_of_real_code_are_parsed(tmp_path, stmt, expected):
    """Single statements with arrays, WITH and RETURNING; no column is left unknown."""
    assert locks(stmt) == expected
    f = tmp_path / "one_stmt.sql"
    f.write_text(DDL + proc("c", stmt), encoding="utf-8")
    r = modes.analyse_pair(str(f), "c", "c", "M")
    assert r["columns_unknown"] == [] and r["unread"] == []


def test_unknown_columns_are_listed(run):
    """The kept edges of an unparsed UPDATE are visible in the report."""
    r = run("M", "UPDATE loan SET days = 2 WHERE CURRENT OF c %% q;")
    assert len(r["columns_unknown"]) == 1


def test_locking_cursor_before_begin_is_deferred(tmp_path):
    """The lock stands in DECLARE, which the parser of the bodies skips."""
    f = tmp_path / "cur.sql"
    for lock, expected in ((" FOR UPDATE", "DEFER"), ("", "-")):
        f.write_text(DDL + "CREATE PROCEDURE c(p int) AS $$\nDECLARE k CURSOR FOR SELECT did FROM desk" + lock
                     + ";\nBEGIN\nOPEN k;\nCLOSE k;\nEND;\n$$ LANGUAGE plpgsql;\n", encoding="utf-8")
        assert verdict(modes.analyse_pair(str(f), "c", "c", "M")) == expected


@pytest.mark.parametrize("stmt", ["EXECUTE 'UPDATE ' || p;", "CALL helper(p);", "TRUNCATE desk;",
                                  "MERGE INTO desk USING room ON did = rid WHEN MATCHED THEN UPDATE SET queue = 1;"])
def test_unread_statement_is_deferred(run, stmt):
    """Nothing else in the two procedures could wait."""
    assert verdict(run("M", stmt, "UPDATE room SET seats = 1 WHERE rid = p;")) == "DEFER"
    assert verdict(run("M", "p := 1;", "UPDATE room SET seats = 1 WHERE rid = p;")) == "-"


def test_unparsed_update_keeps_every_edge():
    """The parser fails, so any column may be changed: strongest mode, check and cascade."""
    broken = "UPDATE loan SET days = 2 WHERE CURRENT OF c %% q"
    assert locks(broken) == {("loan", "FU"), ("member", "KS")}


def test_table_without_ddl_gets_the_strong_mode():
    """No key is known for a table that the file does not declare."""
    assert locks("UPDATE stranger SET a = 1 WHERE b = p") == {("stranger", "FU")}


def test_unread_body_is_deferred(run):
    """END CASE ends the body for the parser; the rest would be lost."""
    body = "CASE p WHEN 1 THEN\nq := 1;\nELSE\nq := 2;\nEND CASE;\nUPDATE desk SET queue = 1 WHERE did = p;"
    assert verdict(run("M", body, BACK)) == "DEFER"


def test_select_into_is_not_a_table(run):
    """Both procedures lock one common table and read into variables of one name."""
    a = "SELECT seats INTO v FROM room WHERE rid = p FOR UPDATE;\nUPDATE desk SET queue = 1 WHERE did = p;"
    r = run("M", a, "UPDATE desk SET queue = 1 WHERE did = p;\nSELECT seats INTO v FROM room WHERE rid = p FOR UPDATE;")
    assert len(r["cycles"]) == 1
    assert {e["holds"]["table"] for e in r["cycles"][0]} == {"desk", "room"}


def test_parts_of_a_with_statement(run):
    """A data-modifying WITH: text order is RISK, the reverse is DEFER."""
    w = "WITH a AS (DELETE FROM desk WHERE did = p RETURNING did) UPDATE room SET seats = 0 FROM a WHERE rid = a.did;"
    assert verdict(run("M", w, BACK)) == "RISK"
    r = run("M", w, "UPDATE desk SET queue = 1 WHERE did = p;\nUPDATE room SET seats = 1 WHERE rid = p;")
    assert verdict(r) == "DEFER" and modes.CTE in json.dumps(r["deferred"])


# ---- names, keys, attribution ----------------------------------------------------------------------
def test_upper_case_ddl_is_read():
    """Upper-case names and a schema prefix; the accepted version finds no edge."""
    ddl = ("CREATE TABLE public.HALL (ID int PRIMARY KEY, N int);\n"
           "CREATE TABLE public.CHAIR (ID int PRIMARY KEY, H int REFERENCES public.HALL(ID));\n")
    assert locks("INSERT INTO chair (id, h) VALUES (p, q)", ddl) == {("chair", "INS"), ("hall", "KS")}


def test_unique_index_makes_a_key_column_but_not_a_partial_one():
    """Only an index that a foreign key could use raises the mode (13.3.2)."""
    idx = "CREATE UNIQUE INDEX u ON desk (queue){};\n"
    assert locks("UPDATE desk SET queue = 1 WHERE did = p", extra=idx.format("")) == {("desk", "FU")}
    assert locks("UPDATE desk SET queue = 1 WHERE did = p", extra=idx.format(" WHERE did > 5")) == {("desk", "NKU")}


def test_only_procedures_on_the_cycle_are_named(tmp_path):
    """Three procedures in one file; the third locks one table of the cycle only."""
    f = tmp_path / "three.sql"
    f.write_text(DDL + proc("up", "UPDATE desk SET queue = 1 WHERE did = p;\nUPDATE room SET seats = 1 WHERE rid = p;")
                 + proc("down", BACK) + proc("alone", "UPDATE desk SET queue = 1 WHERE did = p;"), encoding="utf-8")

    def named(mode):
        return {n for n, rs in collect_findings(str(f), mode)[1].items()
                if any(r["type"] == "deadlock" and r["verdict"] == "RISK" for r in rs)}
    assert named("M") == {"up", "down"}
    assert named("I") == {"up", "down", "alone"}


def test_cycle_of_three_procedures(tmp_path):
    """Three transactions: no two of them can wait for each other alone."""
    ddl, lock = DDL, "UPDATE {} WHERE {} = p;\n"
    d, r, m = lock.format("desk SET queue = 1", "did"), lock.format("room SET seats = 1", "rid"), \
        lock.format("member SET points = 1", "mid")
    f = tmp_path / "ring.sql"
    f.write_text(ddl + proc("x", d + r) + proc("y", r + m) + proc("z", m + d), encoding="utf-8")
    found = collect_findings(str(f), "M")[1]
    assert all(any(k["verdict"] == "RISK" and k["type"] == "deadlock" for k in found[n]) for n in "xyz")
    assert verdict(modes.analyse_pair(str(f), "x", "y", "M")) == "-"


# ---- switch between the modes, row-by-row check, script -----------------------------------------------
def test_default_is_the_accepted_version(tmp_path):
    """The default of the gate gives what mode I gives, and E drops the hidden lock."""
    f = tmp_path / "d.sql"
    f.write_text(DDL + proc("u", "INSERT INTO loan (mid) VALUES (p);\nUPDATE desk SET queue = 1 WHERE did = q;")
                 + proc("v", "UPDATE desk SET queue = 1 WHERE did = q;\nUPDATE member SET points = 1 WHERE mid = p;"),
                 encoding="utf-8")
    assert collect_findings(str(f)) == collect_findings(str(f), "I")
    v = {m: verdict(modes.analyse_pair(str(f), "u", "v", m)) for m in "EIM"}
    assert v == {"E": "-", "I": "RISK", "M": "-"}


def test_row_by_row_only_inside_the_loop(tmp_path):
    """One write after a loop that writes nothing, and one inside a loop."""
    def found(body, flag):
        f = tmp_path / "r.sql"
        f.write_text(proc("k", body), encoding="utf-8")
        p = frontend_pg.load_file(str(f), flag)[0]
        return any(r["type"] == "rbar" for r in analyze_proc(p, frontend_pg.Dialect, flag))
    after = "FOR i IN 1 .. 3 LOOP\nq := q + i;\nEND LOOP;\nUPDATE desk SET queue = q WHERE did = p;"
    inside = "FOR i IN 1 .. 3 LOOP\nIF q > 1 THEN\nUPDATE desk SET queue = q WHERE did = i;\nEND IF;\nEND LOOP;"
    assert found(after, False) and not found(after, True)
    assert found(inside, False) and found(inside, True)


def _manifest(tmp_path, ddl=DDL):
    (tmp_path / "s.sql").write_text(ddl, encoding="utf-8")
    (tmp_path / "a.sql").write_text(proc("take", "INSERT INTO loan (mid) VALUES (p);\nUPDATE desk SET queue = 1 WHERE did = q;"))
    (tmp_path / "b.sql").write_text(proc("drop_member", "UPDATE desk SET queue = 1 WHERE did = q;\nUPDATE member SET card = 'x' WHERE mid = p;"))
    (tmp_path / "manifest.csv").write_text(
        "case,kind,base,schema_file,proc_file,first,second,expected\n"
        "toy1,tpcc,,s.sql,a.sql;b.sql,take,drop_member,open\ntoy2,control,,s.sql,a.sql,take,take,no_deadlock\n")
    return tmp_path / "manifest.csv"


def _script(*args):
    return subprocess.run([sys.executable, "-B", os.path.join(ROOT, "ablation_kst.py"), *map(str, args)],
                          capture_output=True, text=True)


def test_ablation_script(tmp_path):
    """Two toy rows: output, number of times, and no overwriting."""
    m = _manifest(tmp_path)
    r = _script(m, tmp_path / "out")
    assert r.returncode == 0, r.stderr
    with open(tmp_path / "out" / "ablation_kst.csv", newline="") as fh:
        rows = {(x["case"], x["mode"]): x for x in csv.DictReader(fh)}
    assert len(rows) == 6
    assert [rows["toy1", m]["warned"] for m in "EIM"] == ["no", "yes", "yes"]
    assert [rows["toy2", m]["warned"] for m in "EIM"] == ["no", "no", "no"]
    assert len(rows["toy1", "M"]["time_ms_all"].split(";")) == 20
    assert "FOR KEY SHARE" in rows["toy1", "M"]["cycles"] and "foreign key" in rows["toy1", "M"]["cycles"]
    with open(tmp_path / "out" / "ablation_kst.json") as fh:
        edge = json.load(fh)["results"][2]["cycles"][0][0]
    assert edge["holds"]["statement"] and edge["requests"]["mode"]
    again = _script(m, tmp_path / "out")
    assert again.returncode != 0 and "refusing to overwrite" in again.stderr


def test_ablation_check_only(tmp_path):
    """The rehearsal before the official run: the inputs are read, no verdict is given, nothing is written."""
    r = _script(_manifest(tmp_path), tmp_path / "out", "--check-only")
    assert r.returncode == 0 and "inputs read completely: 2 rows, 6 foreign keys" in r.stdout, r.stdout + r.stderr
    assert "warned" not in r.stdout and "defer" not in r.stdout and not (tmp_path / "out").exists()
    (tmp_path / "b.sql").write_text("SELECT 1;")
    r = _script(tmp_path / "manifest.csv", tmp_path / "out", "--check-only")
    assert r.returncode != 0 and "procedure drop_member not found" in r.stderr


def test_ablation_script_stops_when_mode_i_reads_no_key(tmp_path):
    """Upper-case DDL would give mode I no foreign key without a message."""
    r = _script(_manifest(tmp_path, DDL.replace("TABLE loan", "TABLE LOAN").replace("member", "MEMBER")), tmp_path / "out")
    assert r.returncode != 0 and "foreign keys" in r.stderr
    assert not (tmp_path / "out").exists()
