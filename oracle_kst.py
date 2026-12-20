#!/usr/bin/env python3
"""oracle_kst.py: live runs of the KST amendment of 20 December 2026 (measurements 2 and 3).

  cases          two clients call the two procedures of a case: protocol "delayed"
                 (0.05 s between the statements) or "normal" (no pause)
  counter-check  p2 with the exception handler of HammerDB: the client must see no 40P01
                 and the counter of the server must rise; then 10 hold trials with p2
  tpcc-load      create the template database with two warehouses
  tpcc-hold      one procedure keeps all its locks while the other one runs, both directions
  tpcc-pairs     pairs of TPC-C calls that overlap in time

Setup, seeding and calls of the cases come from oracle_pg.py, which is not changed.
The connection is taken as in oracle_pg.py: --dsn, completed by PGHOST, PGPORT, PGUSER.
Only databases whose name starts with "sqlrisk_kst" are used, and port 5432 is refused.
A trial is one line of trials.csv, written when the trial ends. An output folder that
exists is refused. The deadlock counter is read after both server processes are gone.
For a case, "overlapped" counts the trials in which the two clients were active together for
at least 0.2 ms. It does not decide whether a trial is valid; it stands beside every 0 of 500.

--serial is a rehearsal and not a measurement: the second client starts only after the first one
has ended and has left the server. No two calls overlap, so no trial can wait or deadlock. It
shows before the official run whether the files, the arguments and the output are in order. The
output says REHEARSAL and "serial": true, and a trial counts as valid if it ended as it should.
"""
from __future__ import annotations
import argparse
import csv
import datetime
import glob
import hashlib
import json
import os
import platform
import random
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import psycopg2            # noqa: E402
import oracle_pg as old    # noqa: E402

SEED = 20261220
PAUSE = 0.05
BLOCK = 100                # the schema of a case is rebuilt after this many trials
JITTER_CASES = 0.020       # seconds, as in oracle_pg.py
JITTER_TPCC = 0.001         # one call alone takes 1 to 3 ms, so the start delays stay below that
MIN_OVERLAP_MS = 0.2       # above the round trip of an empty statement
COPY_EVERY = 500           # a TPC-C pair gets a fresh copy of the data after this many trials
PREFIX = "sqlrisk_kst"
SERIAL = False              # set by --serial: a rehearsal in which no two calls overlap
TEMPLATE = PREFIX + "_tpcc"
RUN_DB = PREFIX + "_tpcc_run"
HANDLER = ("EXCEPTION\n  WHEN serialization_failure OR deadlock_detected OR no_data_found\n"
           "  THEN ROLLBACK;\n")
NOISE = {"p7": {"23503"}, "p14": {"23503"}, "n1": {"23503"}, "n3": {"23503"}}
FIELDS = ["case", "protocol", "block", "trial", "first", "second", "call0", "call1",
          "delay0_ms", "delay1_ms", "setseed0", "setseed1", "wall_start", "pid0", "pid1",
          "start0_ms", "end0_ms", "start1_ms", "end1_ms", "overlap_ms", "state0", "state1",
          "returned0", "returned1", "message0", "message1", "deadlocks_before",
          "deadlocks_after", "hit_client", "hit_counter", "hit", "valid", "note"]


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


# ------------------------------------------------------------------ output
def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


class Run:
    """The output folder: run.json, trials.csv, summary.json."""

    def __init__(self, out, conn, cases_dir, params, fields=FIELDS):
        if os.path.exists(out):
            sys.exit(f"REFUSED: {out} exists; results are never overwritten")
        os.makedirs(out)
        self.out = out
        with conn.cursor() as c:
            c.execute("SELECT version()")
            version = c.fetchone()[0]
            c.execute("SELECT name, setting, unit, source FROM pg_settings ORDER BY name")
            settings = {n: [s, u, src] for n, s, u, src in c.fetchall()}
        files = [os.path.abspath(__file__), os.path.abspath(old.__file__)]
        files += sorted(glob.glob(os.path.join(cases_dir, "**", "*.*"), recursive=True))
        self.meta = {"command": sys.argv, "started": now(), "finished": None,
                     "seed": SEED, "serial": SERIAL, "parameters": params, "server_version": version,
                     "connection": {k: v for k, v in conn.get_dsn_parameters().items()
                                    if k in ("host", "port", "dbname", "user")},
                     "python": sys.version, "psycopg2": psycopg2.__version__,
                     "platform": platform.platform(), "load_average": os.getloadavg(),
                     "md5": {os.path.relpath(f, HERE): md5(f) for f in files if os.path.isfile(f)},
                     "server_settings": settings}
        self._dump("run.json", self.meta)
        self.fh = open(os.path.join(out, "trials.csv"), "w", newline="")
        self.w = csv.DictWriter(self.fh, fieldnames=fields)
        self.w.writeheader()
        self.fh.flush()
        if SERIAL:
            print("[REHEARSAL] one client after the other, no overlap: these are not results", flush=True)
        print(f"[start] {self.meta['started']}  {version.split(' on ')[0]}  -> {out}", flush=True)

    def _dump(self, name, obj):
        with open(os.path.join(self.out, name), "w") as fh:
            json.dump(obj, fh, indent=1, default=str, ensure_ascii=False)

    def row(self, r):
        self.w.writerow(r)
        self.fh.flush()

    def finish(self, summary):
        self.fh.close()
        self._dump("summary.json", summary)
        self.meta["finished"] = now()
        self._dump("run.json", self.meta)
        print(f"[done ] {self.meta['finished']}  -> {self.out}", flush=True)


# ------------------------------------------------------------------ server
def connect(dsn, dbname=None, autocommit=True):
    conn = psycopg2.connect(dsn, **({"dbname": dbname} if dbname else {}))
    conn.autocommit = autocommit
    return conn


def open_admin(dsn, dbname=None):
    conn = connect(dsn, dbname)
    with conn.cursor() as c:
        c.execute("SELECT current_database(), current_setting('port')")
        db, port = c.fetchone()
    if not db.startswith(PREFIX):
        sys.exit(f"REFUSED: database {db} does not start with {PREFIX}")
    if port == "5432":
        sys.exit("REFUSED: port 5432 belongs to another experiment; set PGHOST and PGPORT")
    return conn


def scalar(conn, sql):
    with conn.cursor() as c:
        c.execute(sql)
        r = c.fetchone()
        return r[0] if r else None


def counter(admin):
    return scalar(admin, "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()")


def wait_gone(admin, pids, limit=15.0):
    """A server process writes its counts before it leaves pg_stat_activity."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if scalar(admin, "SELECT count(*) FROM pg_stat_activity WHERE pid IN (%d, %d)" % tuple(pids)) == 0:
            return
        time.sleep(0.002)
    raise RuntimeError(f"server processes {pids} did not leave")


# ------------------------------------------------------------------ one trial
def describe(e):
    d = e.diag
    return json.dumps({"primary": d.message_primary, "detail": d.message_detail,
                       "context": d.context}, ensure_ascii=False)


def run_pair(dsn, admin, calls, tx, delays, dbname=None, pause=0.0, search_path=None,
             seeds=(None, None), timeout="10s"):
    """Two clients. calls[k] is the list of CALL statements of client k. With tx they form one
    transaction; without it each CALL is sent alone and the procedure may COMMIT or ROLLBACK."""
    conns = [connect(dsn, dbname), connect(dsn, dbname)]
    pids = [c.info.backend_pid for c in conns]
    for k, conn in enumerate(conns):
        with conn.cursor() as c:
            c.execute(f"SET statement_timeout = '{timeout}'")
            if search_path:
                c.execute(f"SET search_path TO {search_path}")
            if seeds[k] is not None:
                c.execute("SELECT setseed(%s)", (seeds[k],))
        conn.autocommit = not tx
    before = counter(admin)
    barrier = threading.Barrier(2)
    state, msg, ret = ["not_run"] * 2, ["", ""], ["", ""]
    start, end = [0.0, 0.0], [0.0, 0.0]
    wall, zero = now(), time.monotonic()

    def worker(k):
        conn = conns[k]
        try:
            with conn.cursor() as c:
                barrier.wait()
                if SERIAL and k:
                    wait_gone(admin, (pids[0], pids[0]))     # until the first client has left
                time.sleep(delays[k])
                start[k] = time.monotonic()
                for i, call in enumerate(calls[k]):
                    if i and pause:
                        c.execute("SELECT pg_sleep(%s)", (pause,))
                    c.execute(call)
                    if c.description:
                        ret[k] = json.dumps(c.fetchone(), default=str, ensure_ascii=False)
            if tx:
                conn.commit()
            end[k] = time.monotonic()
            state[k] = "ok"
        except psycopg2.Error as e:
            end[k] = time.monotonic()
            state[k] = e.pgcode or "ERR"
            msg[k] = describe(e)
        finally:
            conn.close()

    th = [threading.Thread(target=worker, args=(k,)) for k in (0, 1)]
    for x in th:
        x.start()
    for x in th:
        x.join()
    wait_gone(admin, pids)
    after = counter(admin)
    ms = [round((v - zero) * 1000, 3) for v in (start[0], end[0], start[1], end[1])]
    hc, hs = "40P01" in state, after > before
    return {"call0": " | ".join(calls[0]), "call1": " | ".join(calls[1]),
            "delay0_ms": round(delays[0] * 1000, 3), "delay1_ms": round(delays[1] * 1000, 3),
            "setseed0": seeds[0], "setseed1": seeds[1], "wall_start": wall,
            "pid0": pids[0], "pid1": pids[1], "start0_ms": ms[0], "end0_ms": ms[1],
            "start1_ms": ms[2], "end1_ms": ms[3],
            "overlap_ms": round(min(ms[1], ms[3]) - max(ms[0], ms[2]), 3),
            "state0": state[0], "state1": state[1], "returned0": ret[0], "returned1": ret[1],
            "message0": msg[0], "message1": msg[1], "deadlocks_before": before,
            "deadlocks_after": after, "hit_client": hc, "hit_counter": hs, "hit": hc or hs}


def hold(dsn, first, second, dbname=None, search_path=None, seeds=(None, None), probe=None):
    """Client 1 runs `first` and keeps its transaction open; client 2 runs `second` with
    lock_timeout = 1 s. Error 55P03 means that client 2 had to wait. Both roll back."""
    a, b = connect(dsn, dbname, False), connect(dsn, dbname, False)
    r = {"call0": first, "call1": second, "setseed0": seeds[0], "setseed1": seeds[1],
         "wall_start": now(), "pid0": a.info.backend_pid, "pid1": b.info.backend_pid,
         "state0": "ok", "state1": "not_run"}
    zero = time.monotonic()
    try:
        for k, (conn, call) in enumerate(((a, first), (b, second))):
            with conn.cursor() as c:
                c.execute("SET LOCAL statement_timeout = '10s'")
                if k:
                    c.execute("SET LOCAL lock_timeout = '1s'")
                if search_path:
                    c.execute(f"SET LOCAL search_path TO {search_path}")
                if seeds[k] is not None:
                    c.execute("SELECT setseed(%s)", (seeds[k],))
                r[f"start{k}_ms"] = round((time.monotonic() - zero) * 1000, 3)
                try:
                    c.execute(call)
                    r[f"state{k}"] = "ok"
                    if c.description:
                        r[f"returned{k}"] = json.dumps(c.fetchone(), default=str, ensure_ascii=False)
                except psycopg2.Error as e:
                    r[f"state{k}"] = e.pgcode or "ERR"
                    r[f"message{k}"] = describe(e)
                r[f"end{k}_ms"] = round((time.monotonic() - zero) * 1000, 3)
                if r[f"state{k}"] != "ok":
                    break
                if probe and probe[k]:
                    c.execute(probe[k])
                    r["note"] = (r.get("note", "") + f" probe{k}={c.fetchone()[0]}").strip()
            if SERIAL and k == 0:
                conn.rollback()             # a rehearsal: the first call gives its locks back
    finally:
        for conn in (b, a):
            conn.rollback()
            conn.close()
    return r


# ------------------------------------------------------------------ the cases
_PROC = re.compile(r"(?is)(CREATE\s+OR\s+REPLACE\s+PROCEDURE\s+[\w\.]+\s*\([^)]*\)\s*AS\s*\$\$\s*BEGIN\b)"
                   r"(.*?)(\bEND;\s*\$\$)")


def rewrite(text, pause, handler):
    """Put pg_sleep after every statement of a procedure except the last one and a COMMIT, after
    which no lock is held; optionally add HammerDB's handler. Trigger functions stay as they are."""
    def one(m):
        body = m.group(2)
        if (re.search(r"(?i)\b(IF|LOOP|CASE|EXCEPTION|DECLARE|BEGIN)\b|--", body)
                or any(";" in lit for lit in re.findall(r"'[^']*'", body))):
            raise ValueError("only straight-line procedures can be rewritten")
        st = [s.strip() for s in body.split(";") if s.strip()]
        out = []
        for i, s in enumerate(st):
            out.append(f"  {s};\n")
            if pause and i < len(st) - 1 and s.upper() != "COMMIT":
                out.append(f"  PERFORM pg_sleep({pause});\n")
        return m.group(1) + "\n" + "".join(out) + (HANDLER if handler else "") + m.group(3)
    new, n = _PROC.subn(one, text)
    if n == 0:
        raise ValueError("no procedure found")
    return new


def manifest(cases_dir):
    with open(os.path.join(cases_dir, "manifest.csv")) as fh:
        return {r["case"]: r for r in csv.DictReader(fh)}


def prepare(run, cases_dir, case, pause, handler, tag):
    """Write the file that is loaded into the output folder; return its path and directives."""
    src = os.path.join(cases_dir, case["proc_file"])
    text = open(src).read()
    if pause or handler:
        text = rewrite(text, pause, handler)
    d = os.path.join(run.out, "loaded_sql")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{case['case']}_{tag}.sql")
    with open(path, "w") as fh:
        fh.write(text)
    seeds, args = old.oracle_directives(src)
    auto = handler or bool(re.search(r"--\s*ORACLE_TX:\s*autocommit", text))
    return path, seeds, args, not auto


def load(admin, path, seeds):
    admin.autocommit = False       # as oracle_pg.py expects: it commits by itself
    try:
        old.fresh_schema(admin, "")
        sigs = old.setup_case(admin, path)
        with admin.cursor() as c:
            for s in seeds:
                c.execute(s)
        admin.commit()
    finally:
        admin.rollback()
        admin.autocommit = True
    return sigs


def calls_of(case, sigs, args, t):
    out = []
    for k, p in enumerate((case["first"], case["second"])):
        if args:
            out.append([f"CALL {p}({old.fill_args(x.strip(), t)})" for x in args[k].split("|")])
        else:
            out.append([old.call_sql(p, sigs[p], t % 3 + 1)])
    return out


def run_case(dsn, admin, run, cases_dir, case, protocol, trials, pause, handler=False):
    cid = case["case"]
    path, seeds, args, tx = prepare(run, cases_dir, case, pause, handler, protocol)
    rng = random.Random(f"{SEED}:{cid}:{protocol}")
    s = {"case": cid, "protocol": protocol, "pause_s": pause, "one_transaction": tx,
         "trials": 0, "hits": 0, "hits_client": 0, "hits_counter": 0, "unexpected": 0,
         "min_overlap_ms": MIN_OVERLAP_MS, "overlapped": 0, "states": {}}
    t0 = time.monotonic()
    for n in range(trials):
        t = n % BLOCK
        if t == 0:
            sigs = load(admin, path, seeds)
        delays = (rng.uniform(0, JITTER_CASES), rng.uniform(0, JITTER_CASES))
        r = run_pair(dsn, admin, calls_of(case, sigs, args, t), tx, delays, pause=pause,
                     search_path="o")
        states = {r["state0"], r["state1"]}
        r["valid"] = states <= ({"ok", "40P01"} | NOISE.get(cid, set()))
        r.update(case=cid, protocol=protocol, block=n // BLOCK, trial=n,
                 first=case["first"], second=case["second"])
        run.row(r)
        tally(s, r)
        s["overlapped"] += r["overlap_ms"] >= MIN_OVERLAP_MS
    s["seconds"] = round(time.monotonic() - t0, 1)
    print(f"[{protocol:7}] {cid:4} deadlocks {s['hits']:3}/{trials}  (client {s['hits_client']}, "
          f"counter {s['hits_counter']})  overlapped {s['overlapped']}/{trials}  "
          f"states {s['states']}  unexpected {s['unexpected']}  {s['seconds']} s", flush=True)
    return s


def tally(s, r):
    s["trials"] += 1
    s["hits"] += r["hit"]
    s["hits_client"] += r["hit_client"]
    s["hits_counter"] += r["hit_counter"]
    s["unexpected"] += not r["valid"]
    for x in (r["state0"], r["state1"]):
        s["states"][x] = s["states"].get(x, 0) + 1


def cmd_cases(a):
    man = manifest(a.cases_dir)
    ids = a.cases.split(",")
    bad = [c for c in ids if c not in man or man[c]["kind"] == "tpcc"]
    if bad:
        sys.exit(f"unknown case: {bad}")
    trials = a.trials or (100 if a.protocol == "delayed" else 500)
    pause = a.pause if a.protocol == "delayed" else 0.0
    admin = open_admin(a.dsn)
    run = Run(a.out, admin, a.cases_dir, {"cases": ids, "protocol": a.protocol,
                                          "trials": trials, "pause": pause})
    run.finish([run_case(a.dsn, admin, run, a.cases_dir, man[c], a.protocol, trials, pause)
                for c in ids])


def cmd_counter(a):
    case = manifest(a.cases_dir)["p2"]
    admin = open_admin(a.dsn)
    run = Run(a.out, admin, a.cases_dir, {"trials": a.trials, "pause": PAUSE, "hold_trials": 10})
    s = run_case(a.dsn, admin, run, a.cases_dir, case, "handler", a.trials, PAUSE, handler=True)
    path, seeds, args, _tx = prepare(run, a.cases_dir, case, 0.0, False, "hold")
    sigs = load(admin, path, seeds)
    waits = 0
    for n in range(10):
        c = calls_of(case, sigs, args, n)
        r = hold(a.dsn, c[0][0], c[1][0], search_path="o")
        r.update(case="p2", protocol="hold", trial=n, first=case["first"], second=case["second"])
        run.row(r)
        waits += r["state1"] == "55P03"
    ok = s["hits_client"] == 0 and s["hits_counter"] >= a.trials / 2 and waits == 10
    print(f"[hold   ] p2   second call had to wait {waits}/10")
    if SERIAL:
        print("[REHEARSAL] no verdict on the counting method")
    else:
        print(f"[verdict] the counting method {'WORKS' if ok else 'DOES NOT WORK: stop here'}")
    run.finish({"handler": s, "hold_waits": waits, "counting_method_works": None if SERIAL else ok})


# ------------------------------------------------------------------ TPC-C
EXPECTED = {"warehouse": 2, "district": 20, "customer": 60000, "history": 60000, "item": 100000,
            "stock": 200000, "orders": 60000, "new_order": 18000}


def sql_file(conn, path):
    with conn.cursor() as c:
        c.execute(open(path).read())


def cmd_load(a):
    admin = open_admin(a.dsn)
    if scalar(admin, f"SELECT count(*) FROM pg_database WHERE datname = '{TEMPLATE}'"):
        sys.exit(f"REFUSED: database {TEMPLATE} exists")
    run = Run(a.out, admin, a.cases_dir, {"warehouses": 2}, fields=["table", "rows"])
    t0 = time.monotonic()
    with admin.cursor() as c:
        c.execute(f"CREATE DATABASE {TEMPLATE}")
    conn = open_admin(a.dsn, TEMPLATE)
    for f in ("schema_fk.sql", "load.sql", "hammerdb_procs.sql"):
        sql_file(conn, os.path.join(a.cases_dir, "tpcc", f))
        print(f"[load ] {f}  {time.monotonic() - t0:.1f} s", flush=True)
    with conn.cursor() as c:
        c.execute("VACUUM ANALYZE")
    got = {t: scalar(conn, f"SELECT count(*) FROM {t}") for t in (*EXPECTED, "order_line")}
    for t, n in got.items():
        run.row({"table": t, "rows": n})
    keys = scalar(conn, "SELECT count(*) FROM pg_constraint WHERE contype = 'f'")
    want = scalar(conn, "SELECT sum(o_ol_cnt) FROM orders")
    conn.close()
    ok = keys == 10 and all(got[t] == n for t, n in EXPECTED.items()) and got["order_line"] == want
    print(f"[load ] foreign keys {keys}, rows {got}")
    print(f"[verdict] {'data complete' if ok else 'DATA NOT COMPLETE: stop here'}")
    run.finish({"foreign_keys": keys, "rows": got, "complete": ok,
                "seconds": round(time.monotonic() - t0, 1)})


def fresh_copy(main_admin, dsn):
    with main_admin.cursor() as c:
        c.execute(f"DROP DATABASE IF EXISTS {RUN_DB}")
        c.execute(f"CREATE DATABASE {RUN_DB} TEMPLATE {TEMPLATE}")
    return open_admin(dsn, RUN_DB)


def next_order(admin, w, d):
    with admin.cursor() as c:
        c.execute("SELECT o_id, o_c_id FROM orders WHERE o_w_id = %s AND o_d_id = %s AND o_id = "
                  "(SELECT min(no_o_id) FROM new_order WHERE no_w_id = %s AND no_d_id = %s)", (w, d, w, d))
        r = c.fetchone()
    if r is None:
        raise RuntimeError(f"no undelivered order left in warehouse {w}, district {d}")
    return r


def tpcc_call(proc, w, d, c, rng, cust=None):
    """One CALL. cust = (warehouse, district) of the customer if it differs (PAYMENT)."""
    ts = "current_timestamp::timestamp"
    if proc == "NEWORD":
        return f"CALL neword({w}, 2, {d}, {c}, {rng.randint(5, 15)}, 0, '', '', 0, 0, 0, {ts})"
    if proc == "DELIVERY":
        return f"CALL delivery({w}, {rng.randint(1, 10)}, {ts})"
    if proc == "PAYMENT":
        cw, cd = cust or (w, d)
        amount = rng.randint(100, 500000) / 100
        return (f"CALL payment({w}, {d}, {cw}, {cd}, 0, {amount}, NULL, NULL, {c}, "
                + "NULL, " * 23 + f"{ts})")
    if proc == "OSTAT":
        return f"CALL ostat({w}, {d}, {c}, 0, '', '', '', 0, 0, NULL, 0, '')"
    if proc == "SLEV":
        return f"CALL slev({w}, {d}, {rng.randint(10, 20)}, 0)"
    raise ValueError(proc)


def tpcc_pair(admin, first, second, rng):
    """Arguments that make the two calls meet: the same district and customer; with DELIVERY the
    customer whose order is delivered next; two PAYMENT calls pay in different warehouses for
    the same customer, because in one warehouse the second call waits before it holds a lock."""
    w, d, c, order = rng.randint(1, 2), rng.randint(1, 10), rng.randint(1, 3000), None
    if "DELIVERY" in (first, second):
        order, c = next_order(admin, w, d)
    if first == second == "PAYMENT":
        pw = [1, 2]
        rng.shuffle(pw)
        calls = [[tpcc_call("PAYMENT", x, rng.randint(1, 10), c, rng, (w, d))] for x in pw]
    else:
        calls = [[tpcc_call(p, w, d, c, rng)] for p in (first, second)]
    return calls, {"w": w, "d": d, "c": c, "order": order}


def seeds2(rng):
    return (round(rng.uniform(-1, 1), 9), round(rng.uniform(-1, 1), 9))


def carrier_sql(x):
    return (f"SELECT o_carrier_id IS NOT NULL FROM orders WHERE o_w_id = {x['w']} "
            f"AND o_d_id = {x['d']} AND o_id = {x['order']}")


def run_tpcc_pair(dsn, main_admin, run, first, second, trials, limit, make=tpcc_pair, copy=fresh_copy):
    name = f"{first}_{second}"
    rng = random.Random(f"{SEED}:{name}:pairs")
    s = {"case": name, "protocol": "pairs", "trials": 0, "valid": 0, "hits": 0, "hits_client": 0,
         "hits_counter": 0, "unexpected": 0, "states": {}}
    t0, admin, n = time.monotonic(), None, 0
    while s["valid"] < trials and n < limit:
        if n % COPY_EVERY == 0:
            if admin:
                admin.close()
            admin = copy(main_admin, dsn)
        calls, x = make(admin, first, second, rng)
        delays = (rng.uniform(0, JITTER_TPCC), rng.uniform(0, JITTER_TPCC))
        r = run_pair(dsn, admin, calls, False, delays, dbname=admin.info.dbname, seeds=seeds2(rng))
        if x.get("order"):
            x["delivered"] = scalar(admin, carrier_sql(x))
        r["valid"] = ((SERIAL or r["overlap_ms"] >= MIN_OVERLAP_MS)
                      and {r["state0"], r["state1"]} <= {"ok", "40P01"})
        r.update(case=name, protocol="pairs", block=n // COPY_EVERY, trial=n, first=first,
                 second=second, note=json.dumps(x))
        run.row(r)
        tally(s, r)
        s["valid"] += r["valid"]
        n += 1
    admin.close()
    s["seconds"] = round(time.monotonic() - t0, 1)
    print(f"[pairs  ] {name:18} deadlocks {s['hits']}  valid {s['valid']} of {s['trials']} trials  "
          f"states {s['states']}  {s['seconds']} s", flush=True)
    return s


def cmd_pairs(a):
    pairs = [tuple(p.split("/")) for p in a.pairs.split(",")]
    man = manifest(a.cases_dir)
    for p in pairs:
        if "_".join(p) not in man:
            sys.exit(f"unknown pair {p}; write it as in manifest.csv, for example NEWORD/DELIVERY")
    admin = open_admin(a.dsn)
    run = Run(a.out, admin, a.cases_dir, {"pairs": a.pairs, "trials": a.trials, "limit": a.limit,
                                          "min_overlap_ms": MIN_OVERLAP_MS})
    run.finish([run_tpcc_pair(a.dsn, admin, run, *p, a.trials, a.limit) for p in pairs])


def cmd_hold(a):
    main_admin = open_admin(a.dsn)
    run = Run(a.out, main_admin, a.cases_dir, {"trials_per_direction": a.trials})
    result = []
    for first, second in (("NEWORD", "DELIVERY"), ("DELIVERY", "NEWORD")):
        admin = fresh_copy(main_admin, a.dsn)
        rng = random.Random(f"{SEED}:{first}_{second}:hold")
        s = {"first": first, "second": second, "trials": 0, "valid": 0, "waits": 0, "states": {}}
        t0, advanced = time.monotonic(), 0
        while s["valid"] < a.trials and s["trials"] < a.trials * 3 // 2:
            k = s["valid"]
            if k // 20 > advanced:     # every district was used once: go on to the next orders
                advanced = k // 20
                with admin.cursor() as c:
                    c.execute(tpcc_call("DELIVERY", 1, 1, 1, rng))
                    c.execute(tpcc_call("DELIVERY", 2, 1, 1, rng))
            w, d = k % 20 // 10 + 1, k % 10 + 1
            order, cust = next_order(admin, w, d)
            x = {"w": w, "d": d, "order": order}
            probe = [carrier_sql(x) if p == "DELIVERY" else None for p in (first, second)]
            r = hold(a.dsn, tpcc_call(first, w, d, cust, rng), tpcc_call(second, w, d, cust, rng),
                     dbname=RUN_DB, seeds=seeds2(rng), probe=probe)
            waited = r["state1"] == "55P03"
            r["valid"] = r["state0"] == "ok" and r["state1"] in ("ok", "55P03")
            r["note"] = json.dumps({**x, "c": cust, "waited": waited, "probe": r.get("note")})
            r.update(case=f"{first}_{second}", protocol="hold", trial=s["trials"], first=first,
                     second=second)
            run.row(r)
            s["trials"] += 1
            s["valid"] += r["valid"]
            s["waits"] += waited
            key = f"{r['state0']}/{r['state1']}"
            s["states"][key] = s["states"].get(key, 0) + 1
        s["deadlocks"] = counter(admin)
        s["seconds"] = round(time.monotonic() - t0, 1)
        admin.close()
        result.append(s)
        print(f"[hold   ] {first} holds, {second} runs: waits {s['waits']}/{s['valid']} valid trials  "
              f"states {s['states']}  {s['seconds']} s", flush=True)
    run.finish(result)


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=f"dbname={PREFIX}")
    ap.add_argument("--cases-dir", default=os.path.join(HERE, "kst_cases"))
    ap.add_argument("--serial", action="store_true",
                    help="rehearsal: the second client starts after the first has ended")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("cases")
    p.add_argument("--cases", required=True)
    p.add_argument("--protocol", choices=("delayed", "normal"), required=True)
    p.add_argument("--trials", type=int)
    p.add_argument("--pause", type=float, default=PAUSE)
    p.set_defaults(fn=cmd_cases)
    p = sub.add_parser("counter-check")
    p.add_argument("--trials", type=int, default=100)
    p.set_defaults(fn=cmd_counter)
    sub.add_parser("tpcc-load").set_defaults(fn=cmd_load)
    p = sub.add_parser("tpcc-hold")
    p.add_argument("--trials", type=int, default=100)
    p.set_defaults(fn=cmd_hold)
    p = sub.add_parser("tpcc-pairs")
    p.add_argument("--pairs", required=True)
    p.add_argument("--trials", type=int, default=500)
    p.add_argument("--limit", type=int, default=1500)
    p.set_defaults(fn=cmd_pairs)
    for q in sub.choices.values():
        q.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    global SERIAL
    SERIAL = a.serial
    a.fn(a)


if __name__ == "__main__":
    main()
