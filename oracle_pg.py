#!/usr/bin/env python3
"""oracle_pg.py — PostgreSQL execution oracle (PREREG P2 §2; v1 protocols).

v1 covers the two crown-jewel protocols (others follow the same skeleton):
  deadlock (explicit + FK-implicit): two sessions, PCT-style randomized
      jitter, N trials (prereg: N=100 from ceil(ln a / ln(1-p_min)),
      p_min=0.05, a=0.01); POSITIVE iff SQLSTATE 40P01 observed >= 1.
      No lock_timeout (it would mask deadlocks); statement_timeout as fuse.
  trigger_cascade: single CALL; POSITIVE iff stack-depth SQLSTATE 54001
      (engine cap = the documented masking, recorded as-is). Timeout (57014)
      recorded honestly as 'timeout' — protocol amendment decision if seen.
  control (files containing triggers, RISK none): single CALL must complete.

Per case: fresh scratch schema in the target DB, execute the case file's DDL
+ procs verbatim, FK-topology-aware generic seeding (parents first; int cols
1..3, text 'x1'.., numeric 1, bool false), then the protocol.

Everything logged to results/oracle_labels.csv (append-only convention:
refuse to overwrite unless --force).

Usage:
  python3 oracle_pg.py --dsn "dbname=sqlrisk_oracle" [--corpus corpus_gen]
                       [--trials 100] [--only deadlock,trigger_cascade]
Requires: pip install psycopg2-binary ; createdb sqlrisk_oracle
"""
from __future__ import annotations
import argparse
import csv
import os
import random
import re
import sys
import threading
import time

try:
    import psycopg2
except ImportError:
    sys.exit("pip install psycopg2-binary first (see requirements.txt)")

SEED = 20260813


# ---------------------------------------------------------------- parsing
def headers(path):
    metas, cur = [], {}
    for ln in open(path).read().splitlines():
        m = re.match(r"\s*--\s*(PROC|RISK|SUBTYPE):\s*(.+)", ln)
        if m:
            if m.group(1) == "PROC" and cur:
                metas.append(cur)
                cur = {}
            cur[m.group(1)] = m.group(2).strip()
    if cur:
        metas.append(cur)
    return metas


def strip_comments(text):
    return "\n".join(ln for ln in text.splitlines() if not re.match(r"\s*--", ln))


def tables_and_fks(text):
    """[(table, [cols=(name,type)], [fk_parents])] in file order."""
    out = []
    for m in re.finditer(r"(?is)CREATE\s+TABLE\s+([\w\.]+)\s*\((.*?)\)\s*;", text):
        tname, body = m.group(1).strip(), m.group(2)
        cols, parents = [], []
        for part in re.split(r",(?![^()]*\))", body):
            part = part.strip()
            fk = re.match(r"(?i)FOREIGN\s+KEY\s*\([^)]*\)\s*REFERENCES\s+([\w\.]+)", part)
            if fk:
                parents.append(fk.group(1))
                continue
            cm = re.match(r"([a-z_][\w]*)\s+(\w+)", part, re.I)
            if cm and cm.group(1).upper() not in ("PRIMARY", "FOREIGN", "CONSTRAINT",
                                                  "UNIQUE", "CHECK"):
                cols.append((cm.group(1), cm.group(2).lower()))
                if re.search(r"(?i)REFERENCES\s+([\w\.]+)", part):
                    parents.append(re.search(r"(?i)REFERENCES\s+([\w\.]+)", part).group(1))
        out.append((tname, cols, parents))
    return out


def proc_signatures(text):
    """{proc_name: [(arg, type), ...]}"""
    sigs = {}
    for m in re.finditer(r"(?is)CREATE\s+(?:OR\s+REPLACE\s+)?PROCEDURE\s+([\w\.]+)\s*\((.*?)\)", text):
        args = []
        for part in m.group(2).split(","):
            part = part.strip()
            am = re.match(r"([a-z_][\w]*)\s+(\w+)", part, re.I)
            if am:
                args.append((am.group(1), am.group(2).lower()))
        sigs[m.group(1).strip()] = args
    return sigs


def seed_value(coltype, i):
    if coltype in ("int", "integer", "bigint", "smallint", "serial"):
        return str(i)
    if coltype in ("numeric", "real", "float8", "decimal"):
        return "1"
    if coltype in ("bool", "boolean"):
        return "false"
    return f"'x{i}'"


def arg_value(argtype, i):
    return {"int": str(i), "integer": str(i), "numeric": "1",
            "text": f"'x{i}'"}.get(argtype, "1")


# ---------------------------------------------------------------- db ops
def fresh_schema(conn, case_id):
    with conn.cursor() as c:
        c.execute("DROP SCHEMA IF EXISTS o CASCADE")
        c.execute("CREATE SCHEMA o")
        c.execute("SET search_path TO o")
    conn.commit()


_TRIG_STMT_RE = re.compile(r"(?is)CREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\b.*?;")


def setup_case(conn, path):
    raw = open(path).read()
    clean = strip_comments(raw)
    triggers = _TRIG_STMT_RE.findall(clean)
    without_triggers = _TRIG_STMT_RE.sub("", clean)
    with conn.cursor() as c:
        c.execute("SET search_path TO o")
        c.execute(without_triggers)
        # seeding: parents-first topological pass (2 rounds is enough at this depth)
        tabs = tables_and_fks(clean)
        done = set()
        for _round in range(3):
            for tname, cols, parents in tabs:
                if tname in done or any(p not in done for p in parents if p != tname):
                    continue
                colnames = [n for n, t in cols if t != "serial"]
                for i in (1, 2, 3):
                    vals = ", ".join(seed_value(t, i) for n, t in cols if t != "serial")
                    if colnames:
                        c.execute(f"INSERT INTO {tname} ({', '.join(colnames)}) "
                                  f"VALUES ({vals}) ON CONFLICT DO NOTHING")
                done.add(tname)
        for tstmt in triggers:      # triggers AFTER seeding (else cascades fire on seed)
            c.execute(tstmt)
    conn.commit()
    return proc_signatures(clean)


def call_sql(proc, sig, i):
    args = ", ".join(arg_value(t, i) for _n, t in sig)
    return f"CALL {proc}({args})"


# ---------------------------------------------------------------- protocols
def oracle_directives(path):
    raw = open(path).read()
    seeds = re.findall(r"--\s*ORACLE_SEED:\s*(.+)", raw)
    am = re.search(r"--\s*ORACLE_ARGS:\s*w0=(.*?);\s*w1=(.*)", raw)
    args = (am.group(1).strip(), am.group(2).strip()) if am else None
    return seeds, args


def fill_args(tmpl, t):
    return (tmpl.replace("{odd}", str(2 * t + 1))
                .replace("{even}", str(2 * t + 2))
                .replace("{t}", str(t)))


def deadlock_protocol(dsn, path, procs2, sigs, trials, rng, arg_templates=None):
    hits, errors = 0, {}
    for t in range(trials):
        barrier = threading.Barrier(2)
        states = [None, None]

        def worker(k, proc, delay):
            conn = psycopg2.connect(dsn)
            conn.autocommit = False
            try:
                with conn.cursor() as c:
                    c.execute("SET search_path TO o")
                    c.execute("SET statement_timeout = '5s'")
                barrier.wait()
                time.sleep(delay)
                with conn.cursor() as c:
                    if arg_templates:
                        # '|' = sequential CALLs of the same proc inside ONE
                        # transaction (two-lock cycles need two acquisitions
                        # per worker; single-call templates unchanged)
                        for part in arg_templates[k].split("|"):
                            c.execute(f"CALL {proc}({fill_args(part.strip(), t)})")
                    else:
                        c.execute(call_sql(proc, sigs.get(proc, []), (t % 3) + 1))
                conn.commit()
                states[k] = "ok"
            except psycopg2.Error as e:
                states[k] = e.pgcode or "ERR"
                conn.rollback()
            finally:
                conn.close()

        d1, d2 = rng.uniform(0, 0.02), rng.uniform(0, 0.02)
        th = [threading.Thread(target=worker, args=(0, procs2[0], d1)),
              threading.Thread(target=worker, args=(1, procs2[1], d2))]
        for x in th:
            x.start()
        for x in th:
            x.join()
        for s in states:
            if s == "40P01":
                hits += 1
                break
        for s in states:
            if s and s != "ok":
                errors[s] = errors.get(s, 0) + 1
    return hits, errors


def single_call_protocol(dsn, proc, sig):
    conn = psycopg2.connect(dsn)
    conn.autocommit = False
    code = "ok"
    try:
        with conn.cursor() as c:
            c.execute("SET search_path TO o")
            c.execute("SET statement_timeout = '5s'")
            c.execute(call_sql(proc, sig, 1))
        conn.commit()
    except psycopg2.Error as e:
        code = e.pgcode or "ERR"
        conn.rollback()
    finally:
        conn.close()
    return code


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", default="dbname=sqlrisk_oracle")
    ap.add_argument("--corpus", default="corpus_gen")
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--only", default="deadlock,trigger_cascade,control")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    only = set(a.only.split(","))
    out_path = os.path.join("results", "oracle_labels.csv")
    if os.path.exists(out_path) and not a.force:
        sys.exit(f"{out_path} already exists (append-only) — use --force to overwrite")

    manifest = {}
    with open(os.path.join("results", "corpus_manifest.csv")) as fh:
        for row in csv.DictReader(fh):
            manifest[row["case_id"]] = row

    rng = random.Random(f"{SEED}:oracle")
    rows = []
    admin = psycopg2.connect(a.dsn)
    admin.autocommit = True

    files = sorted(f for f in os.listdir(a.corpus) if f.endswith(".sql"))
    for fname in files:
        cid = os.path.splitext(fname)[0]
        risk = manifest.get(cid, {}).get("risk", "?")
        proto = ("deadlock" if risk == "deadlock" else
                 "trigger_cascade" if risk == "trigger_cascade" else
                 "control" if risk == "none" and "trigger" in fname else None)
        if proto is None or proto not in only:
            continue
        path = os.path.join(a.corpus, fname)
        if "ORACLE: pending_protocol" in open(path).read():
            rows.append({"case_id": cid, "protocol": proto, "observed": "SKIP:pending_protocol",
                         "hits": "", "trials": "", "confirmed": "PENDING"})
            print(f"[skip           ] {cid:48} pending oracle protocol (prereg amendment)")
            continue
        metas = headers(path)
        fresh_schema(admin, cid)
        try:
            sigs = setup_case(admin, path)
        except psycopg2.Error as e:
            rows.append({"case_id": cid, "protocol": proto, "observed": f"SETUP_FAIL:{e.pgcode}",
                         "hits": "", "trials": "", "confirmed": "SETUP_FAIL"})
            print(f"[{proto:16}] {cid:48} SETUP_FAIL {e.pgcode}")
            continue

        if proto == "deadlock":
            seeds, arg_templates = oracle_directives(path)
            if seeds:
                with admin.cursor() as c:
                    c.execute("SET search_path TO o")
                    for st in seeds:
                        c.execute(st)
            pnames = [m["PROC"] for m in metas if m.get("PROC")]
            target = [p for p in sigs if p.split(".")[-1] in
                      {n.split(".")[-1] for n in pnames}][:2]
            if len(target) < 2:
                target = (list(sigs) * 2)[:2]      # single-proc swap case
            hits, errs = deadlock_protocol(a.dsn, path, target, sigs, a.trials,
                                           rng, arg_templates)
            confirmed = hits >= 1
            rows.append({"case_id": cid, "protocol": proto,
                         "observed": f"errors={errs}", "hits": hits,
                         "trials": a.trials, "confirmed": confirmed})
            print(f"[deadlock       ] {cid:48} hits={hits}/{a.trials} errs={errs} -> {confirmed}")
        else:
            proc = list(sigs)[0] if sigs else None   # trigger fns are FUNCTIONs, not in sigs
            code = single_call_protocol(a.dsn, proc, sigs.get(proc, []))
            if proto == "trigger_cascade":
                confirmed = (code == "54001")
            else:
                confirmed = (code == "ok")
            rows.append({"case_id": cid, "protocol": proto, "observed": code,
                         "hits": "", "trials": 1, "confirmed": confirmed})
            print(f"[{proto:16}] {cid:48} code={code} -> {confirmed}")

    os.makedirs("results", exist_ok=True)
    with open(out_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["case_id", "protocol", "observed",
                                           "hits", "trials", "confirmed"])
        w.writeheader()
        w.writerows(rows)
    n_ok = sum(1 for r in rows if r["confirmed"] is True or r["confirmed"] == "True")
    print(f"\n[oracle] {len(rows)} cases -> {out_path} ; confirmed={n_ok}/{len(rows)}")


if __name__ == "__main__":
    main()
