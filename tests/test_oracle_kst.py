"""Tests of oracle_kst.py with toy procedures (tests/toy). They need a PostgreSQL server that is
reached through PGHOST and PGPORT; the database sqlrisk_kst_test is created and dropped."""
import csv
import json
import os
import sys

import psycopg2
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import oracle_kst as k  # noqa: E402

if os.environ.get("PGPORT", "5432") == "5432" or not os.environ.get("PGHOST"):
    pytest.skip("needs its own server: PGHOST and PGPORT (not 5432)", allow_module_level=True)

TOY = os.path.join(HERE, "toy")
DSN = "dbname=sqlrisk_kst_test"


@pytest.fixture(scope="module")
def admin():
    root = psycopg2.connect("dbname=postgres")
    root.autocommit = True
    with root.cursor() as c:
        c.execute("DROP DATABASE IF EXISTS sqlrisk_kst_test")
        c.execute("CREATE DATABASE sqlrisk_kst_test")
    conn = k.open_admin(DSN)
    yield conn
    conn.close()
    with root.cursor() as c:
        c.execute("DROP DATABASE sqlrisk_kst_test")


def go(admin, tmp_path, case, n, pause=k.PAUSE, handler=False):
    run = k.Run(str(tmp_path / "out"), admin, TOY, {})
    s = k.run_case(DSN, admin, run, TOY, k.manifest(TOY)[case], "toy", n, pause, handler)
    run.finish(s)
    rows = list(csv.DictReader(open(tmp_path / "out" / "trials.csv")))
    assert len(rows) == n
    return s, rows


def test_pair_that_must_deadlock(admin, tmp_path):
    s, rows = go(admin, tmp_path, "dead", 8)
    assert (s["hits"], s["hits_client"], s["hits_counter"]) == (8, 8, 8)
    assert all(sorted((r["state0"], r["state1"])) == ["40P01", "ok"] for r in rows)
    assert "waits for" in rows[0]["message0"] + rows[0]["message1"]


def test_pair_that_cannot_deadlock(admin, tmp_path):
    s, rows = go(admin, tmp_path, "safe", 12)
    assert s["hits"] == 0 and s["states"] == {"ok": 24}
    assert all(float(r["overlap_ms"]) > 20 for r in rows)      # both really ran together


def test_overlapped_trials_are_counted(admin, tmp_path, monkeypatch, capsys):
    """The number beside every 0 of 500: trials that overlap by at least 0.2 ms, the limit included."""
    s, rows = go(admin, tmp_path, "safe", 6)                    # with pauses: all overlap
    assert s["overlapped"] == 6 and s["min_overlap_ms"] == 0.2
    assert "overlapped 6/6" in capsys.readouterr().out
    real, values = k.run_pair, iter([-3.0, 0.0, 0.199, 0.2, 5.0, 0.201])
    monkeypatch.setattr(k, "run_pair", lambda *a, **kw: {**real(*a, **kw), "overlap_ms": next(values)})
    s, rows = go(admin, tmp_path / "b", "safe", 6, pause=0)
    assert s["overlapped"] == 3 and s["unexpected"] == 0 and s["trials"] == 6
    assert [r["valid"] for r in rows] == ["True"] * 6            # overlap does not decide validity
    assert json.load(open(tmp_path / "b" / "out" / "summary.json"))["overlapped"] == 3
    assert "overlapped 3/6" in capsys.readouterr().out


def test_calls_one_after_the_other_are_not_overlapped(admin, tmp_path, monkeypatch):
    real = k.run_pair
    monkeypatch.setattr(k, "run_pair", lambda d, a, c, tx, delays, **kw: real(d, a, c, tx, (0.0, 0.1), **kw))
    s, rows = go(admin, tmp_path, "dead", 4, pause=0)
    assert (s["overlapped"], s["hits"], s["trials"]) == (0, 0, 4)
    assert all(float(r["overlap_ms"]) < 0 for r in rows)


def test_commit_releases_the_first_row(admin, tmp_path):
    s, _rows = go(admin, tmp_path, "cut", 12)
    assert s["hits"] == 0 and s["one_transaction"] is False and s["states"] == {"ok": 24}


def test_procedure_that_catches_the_deadlock(admin, tmp_path):
    s, _rows = go(admin, tmp_path, "dead", 8, handler=True)
    assert (s["hits_client"], s["hits_counter"], s["hits"]) == (0, 8, 8)
    assert s["states"] == {"ok": 16}


def test_handler_inside_a_transaction_is_the_old_blind_spot(admin, tmp_path):
    """Why oracle_pg.py would report zero: the ROLLBACK of the handler fails with 2D000."""
    case = k.manifest(TOY)["dead"]
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    path, seeds, args, _tx = k.prepare(run, TOY, case, k.PAUSE, True, "x")
    sigs = k.load(admin, path, seeds)
    r = k.run_pair(DSN, admin, k.calls_of(case, sigs, args, 0), True, (0, 0), search_path="o")
    assert "2D000" in (r["state0"], r["state1"]) and not r["hit_client"] and r["hit_counter"]


def test_counter_belongs_to_its_trial_and_fresh_copies(admin, tmp_path, monkeypatch):
    """Caught deadlocks in every second trial: the counter must rise in exactly these trials."""
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    case = k.manifest(TOY)["dead"]
    path, seeds, _args, _tx = k.prepare(run, TOY, case, k.PAUSE, True, "x")
    k.load(admin, path, seeds)
    with admin.cursor() as c:
        c.execute("ALTER DATABASE sqlrisk_kst_test SET search_path TO o")
    copies, n = [], [0]

    def copy(_main, dsn):
        copies.append(n[0])
        return k.open_admin(dsn)

    def make(_admin, _f, _s, _rng):
        n[0] += 1
        second = "toy_two(2, 1)" if n[0] % 2 else "toy_two(1, 2)"
        return [["CALL toy_two(1, 2)"], ["CALL " + second]], {}

    monkeypatch.setattr(k, "COPY_EVERY", 4)
    s = k.run_tpcc_pair(DSN, admin, run, "dead", "dead", 10, 30, make, copy)
    run.finish(s)
    rows = list(csv.DictReader(open(tmp_path / "o" / "trials.csv")))
    assert [r["hit_counter"] for r in rows] == ["True", "False"] * 5
    assert s["hits"] == 5 and s["hits_client"] == 0 and s["valid"] == 10
    assert copies == [0, 4, 8]


def test_calls_that_do_not_overlap_are_not_valid(admin, tmp_path, monkeypatch):
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    k.load(admin, os.path.join(TOY, "toy.sql"), [])
    monkeypatch.setattr(k, "JITTER_TPCC", 0.0)
    real = k.run_pair
    monkeypatch.setattr(k, "run_pair", lambda d, a, c, tx, delays, **kw:
                        real(d, a, c, tx, (0.0, 0.1), **{**kw, "search_path": "o"}))

    def make(*_a):
        return [["CALL toy_quick(1)"], ["CALL toy_quick(1)"]], {}
    s = k.run_tpcc_pair(DSN, admin, run, "q", "q", 3, 6, make, lambda _m, d: k.open_admin(d))
    run.finish(s)
    assert (s["trials"], s["valid"], s["hits"]) == (6, 0, 0)


def test_hold_sees_a_wait_and_no_wait(admin):
    k.load(admin, os.path.join(TOY, "toy.sql"),
           ["INSERT INTO box SELECT g, 0 FROM generate_series(0, 9) g ON CONFLICT DO NOTHING"])
    r = k.hold(DSN, "CALL toy_two(1, 2)", "CALL toy_two(3, 2)", search_path="o")
    assert (r["state0"], r["state1"]) == ("ok", "55P03")
    r = k.hold(DSN, "CALL toy_two(1, 2)", "CALL toy_two(3, 4)", search_path="o",
               probe=["SELECT n FROM box WHERE id = 1", None])
    assert (r["state0"], r["state1"]) == ("ok", "ok") and "probe0=2" in r["note"]
    # the seeding gives rows 1, 2, 3 the values 1, 2, 3: the open call made row 1 a 2, and
    # after both rollbacks the sum is 1 + 2 + 3 again
    assert k.scalar(admin, "SELECT sum(n) FROM o.box") == 6


def test_blocks_rebuild_the_schema(admin, tmp_path, monkeypatch):
    monkeypatch.setattr(k, "BLOCK", 3)
    _s, rows = go(admin, tmp_path, "safe", 7, pause=0)
    assert [r["call0"] for r in rows] == [f"CALL toy_up({t}, 900)" for t in (0, 1, 2, 0, 1, 2, 0)]
    assert [r["block"] for r in rows] == list("0001112")


def test_rewrite():
    text = open(os.path.join(TOY, "toy_commit.sql")).read()
    new = k.rewrite(text, 0.05, False)
    body = new.split("PROCEDURE toy_two")[1].split("END;")[0]
    assert [ln.strip() for ln in body.splitlines()[2:]] == [
        "UPDATE box SET n = n + 1 WHERE id = a;", "PERFORM pg_sleep(0.05);", "COMMIT;",
        "UPDATE box SET n = n + 1 WHERE id = b;"]
    assert k.rewrite(text, 0, True).count("THEN ROLLBACK;") == 3
    with pytest.raises(ValueError):
        k.rewrite("CREATE OR REPLACE PROCEDURE p(a int) AS $$ BEGIN IF a THEN x; END IF; END; $$", 1, False)


def test_refusals(admin, tmp_path):
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    run.finish([])
    meta = json.load(open(tmp_path / "o" / "run.json"))
    assert meta["finished"] and meta["server_settings"]["deadlock_timeout"][0] == "1000"
    assert "oracle_kst.py" in meta["md5"]
    with pytest.raises(SystemExit, match="exists"):
        k.Run(str(tmp_path / "o"), admin, TOY, {})
    with pytest.raises(SystemExit, match="does not start"):
        k.open_admin("dbname=postgres")


def test_tpcc_hold_loop(admin, tmp_path, monkeypatch):
    """The loop of tpcc-hold with toy calls: a first call that fails is repeated and not counted,
    waits are counted, every 20 valid trials the next orders are used."""
    k.load(admin, os.path.join(TOY, "toy.sql"),
           ["INSERT INTO box SELECT g, 0 FROM generate_series(0, 99) g ON CONFLICT DO NOTHING"])
    log = []

    def call(proc, w, d, c, rng, cust=None):
        log.append((proc, w, d))
        if proc == "NEWORD":                # every 7th call fails with 22012
            bad = sum(p == "NEWORD" for p, _w, _d in log) % 7 == 0
            return "SELECT 1/0" if bad else f"CALL o.toy_two({d}, {20 + d})"
        return f"CALL o.toy_two({d if d % 2 else 40 + d}, {60 + d})"     # meets NEWORD for odd d

    monkeypatch.setattr(k, "fresh_copy", lambda _m, dsn: k.open_admin(dsn))
    monkeypatch.setattr(k, "RUN_DB", "sqlrisk_kst_test")
    monkeypatch.setattr(k, "tpcc_call", call)
    monkeypatch.setattr(k, "next_order", lambda _a, w, d: (1, 1))
    monkeypatch.setattr(k, "carrier_sql", lambda x: "SELECT true")
    monkeypatch.setattr(k, "open_admin", lambda dsn, db=None, f=k.open_admin: f(DSN))
    k.main(["--dsn", DSN, "--cases-dir", TOY, "tpcc-hold", "--trials", "24",
            "--out", str(tmp_path / "o")])
    a, b = json.load(open(tmp_path / "o" / "summary.json"))
    rows = list(csv.DictReader(open(tmp_path / "o" / "trials.csv")))
    for s in (a, b):                        # 24 valid trials, districts 1..10, 1..10, 1..4
        assert s["valid"] == 24 and s["waits"] == 12 and s["trials"] > 24
    assert a["states"]["22012/not_run"] == a["trials"] - 24
    assert b["states"]["ok/22012"] == b["trials"] - 24
    assert sum(r["valid"] == "True" for r in rows) == 48
    assert log.count(("DELIVERY", 2, 1)) >= 2          # the next orders were used once per direction


def test_short_calls_overlap(admin, tmp_path):
    """Calls of about 1 ms, as short as PAYMENT, must give enough valid trials."""
    k.load(admin, os.path.join(TOY, "toy.sql"), [])
    with admin.cursor() as c:
        c.execute("CREATE OR REPLACE PROCEDURE o.toy_ms() AS $$ BEGIN PERFORM pg_sleep(0.001); END; $$ LANGUAGE plpgsql")
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    s = k.run_tpcc_pair(DSN, admin, run, "ms", "ms", 200, 600,
                        lambda *_a: ([["CALL o.toy_ms()"], ["CALL o.toy_ms()"]], {}),
                        lambda _m, d: k.open_admin(d))
    run.finish(s)
    print(s)
    assert s["valid"] == 200 and s["hits"] == 0


def test_command_counter_check(admin, tmp_path, capsys):
    """The toy manifest calls its own deadlock pair p2; the real p2 is not used here."""
    base = ["--dsn", DSN, "--cases-dir", TOY, "counter-check", "--trials", "6"]
    k.main([*base, "--out", str(tmp_path / "o")])
    s = json.load(open(tmp_path / "o" / "summary.json"))
    assert s["counting_method_works"] and s["hold_waits"] == 10
    assert (s["handler"]["hits_client"], s["handler"]["hits_counter"]) == (0, 6)
    assert "THEN ROLLBACK" in open(tmp_path / "o" / "loaded_sql" / "p2_handler.sql").read()
    assert "WORKS" in capsys.readouterr().out


def test_command_cases(admin, tmp_path):
    base = ["--dsn", DSN, "--cases-dir", TOY, "cases", "--protocol", "normal"]
    k.main([*base, "--cases", "safe,cut", "--trials", "20", "--out", str(tmp_path / "o")])
    s = json.load(open(tmp_path / "o" / "summary.json"))
    assert [(x["case"], x["trials"], x["hits"], x["pause_s"]) for x in s] == [("safe", 20, 0, 0.0), ("cut", 20, 0, 0.0)]
    rows = list(csv.DictReader(open(tmp_path / "o" / "trials.csv")))
    for x in s:                                 # the summary agrees with the raw values
        assert x["overlapped"] == sum(float(r["overlap_ms"]) >= 0.2 for r in rows if r["case"] == x["case"])
    text = open(os.path.join(TOY, "toy.sql")).read()
    assert open(tmp_path / "o" / "loaded_sql" / "safe_normal.sql").read() == text    # unchanged
    with pytest.raises(SystemExit, match="unknown case"):
        k.main([*base, "--cases", "nope", "--out", str(tmp_path / "p")])
    with pytest.raises(SystemExit, match="exists"):
        k.main([*base, "--cases", "safe", "--out", str(tmp_path / "o")])


def test_two_payments_use_two_warehouses_and_one_customer():
    import random
    rng = random.Random(1)
    for _ in range(50):
        calls, x = k.tpcc_pair(None, "PAYMENT", "PAYMENT", rng)
        args = [c[0].split("(", 1)[1].split(", ") for c in calls]
        assert {args[0][0], args[1][0]} == {"1", "2"}
        assert args[0][2:4] == args[1][2:4] == [str(x["w"]), str(x["d"])]
        assert args[0][8] == args[1][8] == str(x["c"])
        assert len(args[0]) == 33


def test_counter_is_read_after_both_processes_left(admin, monkeypatch):
    c1, c2 = k.connect(DSN), k.connect(DSN)
    pids = [c1.info.backend_pid, c2.info.backend_pid]
    c1.close()
    with pytest.raises(RuntimeError):           # one process is still there
        k.wait_gone(admin, pids, 0.3)
    c2.close()
    k.wait_gone(admin, pids)
    order = []
    for name in ("wait_gone", "counter"):
        f = getattr(k, name)
        monkeypatch.setattr(k, name, lambda *a, f=f, name=name: (order.append(name), f(*a))[1])
    k.run_pair(DSN, admin, [["SELECT 1"], ["SELECT 1"]], False, (0, 0))
    assert order == ["counter", "wait_gone", "counter"]


def test_rehearsal_never_overlaps(admin, tmp_path, monkeypatch, capsys):
    """--serial: the pair that must deadlock cannot, and its second client starts after the first left."""
    base = ["--dsn", DSN, "--cases-dir", TOY]
    k.main([*base, "--serial", "cases", "--protocol", "delayed", "--cases", "dead", "--trials", "5",
            "--out", str(tmp_path / "s")])
    s = json.load(open(tmp_path / "s" / "summary.json"))[0]
    rows = list(csv.DictReader(open(tmp_path / "s" / "trials.csv")))
    assert (s["trials"], s["hits"], s["overlapped"], s["unexpected"]) == (5, 0, 0, 0)
    assert all(float(r["start1_ms"]) >= float(r["end0_ms"]) for r in rows)
    assert json.load(open(tmp_path / "s" / "run.json"))["serial"] is True
    assert "REHEARSAL" in capsys.readouterr().out
    k.main([*base, "cases", "--protocol", "delayed", "--cases", "dead", "--trials", "5",
            "--out", str(tmp_path / "m")])                    # the same command without the switch
    s = json.load(open(tmp_path / "m" / "summary.json"))[0]
    assert (s["hits"], s["overlapped"]) == (5, 5)
    assert json.load(open(tmp_path / "m" / "run.json"))["serial"] is False
    assert "REHEARSAL" not in capsys.readouterr().out


def test_rehearsal_of_pairs_hold_and_counter(admin, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(k, "SERIAL", True)
    run = k.Run(str(tmp_path / "o"), admin, TOY, {})
    k.load(admin, os.path.join(TOY, "toy.sql"),
           ["INSERT INTO box SELECT g, 0 FROM generate_series(0, 9) g ON CONFLICT DO NOTHING"])
    with admin.cursor() as c:
        c.execute("CREATE OR REPLACE PROCEDURE o.toy_ms() AS $$ BEGIN PERFORM pg_sleep(0.001); END; $$ LANGUAGE plpgsql")
    s = k.run_tpcc_pair(DSN, admin, run, "ms", "ms", 3, 6,
                        lambda *_a: ([["CALL o.toy_ms()"], ["CALL o.toy_ms()"]], {}),
                        lambda _m, d: k.open_admin(d))
    run.finish(s)
    assert (s["trials"], s["valid"], s["hits"]) == (3, 3, 0)            # counted without an overlap
    r = k.hold(DSN, "CALL toy_two(1, 2)", "CALL toy_two(3, 2)", search_path="o")
    assert (r["state0"], r["state1"]) == ("ok", "ok")                   # the locks were given back
    k.main(["--dsn", DSN, "--cases-dir", TOY, "--serial", "counter-check", "--trials", "3",
            "--out", str(tmp_path / "c")])
    s = json.load(open(tmp_path / "c" / "summary.json"))
    assert s["counting_method_works"] is None and s["hold_waits"] == 0 and s["handler"]["hits"] == 0
    assert "no verdict" in capsys.readouterr().out
