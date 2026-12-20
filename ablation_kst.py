#!/usr/bin/env python3
"""ablation_kst.py — what the modes E, I and M report for every registered case.

Usage: python3 -B ablation_kst.py MANIFEST OUTDIR [--repeats 20] [--modes EIM] [--check-only]

MANIFEST  manifest.csv with case,kind,base,schema_file,proc_file,first,second,expected;
          files relative to its folder; several procedure files are separated by ";"
OUTDIR    receives ablation_kst.csv (one row per case and mode) and
          ablation_kst.json (the same with every cycle, every time and the hashes
          of all inputs and of the code). Existing results are never overwritten.

No database is used. Before any verdict is computed, the script checks for every
row that both procedures are found and that I and M read every foreign key that
the DDL declares; if not, it stops and writes nothing. (The accepted version
compares table names as they are written: an upper-case DDL would give mode I no
foreign key and no message.) --check-only ends after this check: it analyses no
pair, prints no verdict and writes nothing.

The time is that of one whole analysis of the pair: read the file, parse, check.
One untimed pass comes first; the modes take turns within every repeat.
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import platform
import re
import statistics
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import networkx                                               # noqa: E402
import sqlglot                                                # noqa: E402
from analyzers.modes import analyse_pair, edge_text, load      # noqa: E402
from frontend.common import strip_block_comments              # noqa: E402

COLUMNS = ["case", "kind", "base", "schema_file", "proc_file", "first", "second", "expected"]
KINDS = {"deadlock", "control", "tpcc"}
CODE = ["ablation_kst.py", "analyzers/analyzers.py", "analyzers/implicit.py", "analyzers/modes.py",
        "frontend/common.py", "frontend/frontend_pg.py", "frontend/lock_ops.py",
        "frontend/schema_pg.py", "ir/ir.py", "ir/schema.py"]


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def read_manifest(path):
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != COLUMNS:
            sys.exit(f"manifest header is {reader.fieldnames}, expected {COLUMNS}")
        rows = list(reader)
    names = [r["case"] for r in rows]
    if not rows or len(set(names)) != len(names):
        sys.exit("manifest is empty or names a case twice")
    for r in rows:
        if r["kind"] not in KINDS:
            sys.exit(f"{r['case']}: unknown kind {r['kind']!r}")
    return rows


def source_files(row):
    files = [f.strip() for f in [row["schema_file"], *row["proc_file"].split(";")] if f.strip()]
    return list(dict.fromkeys(files))


def join_sources(row, folder, tmp):
    """One file with the schema first, as the front end of the tool expects it."""
    target = os.path.join(tmp, re.sub(r"\W", "_", row["case"]) + ".sql")
    parts = []
    for f in source_files(row):
        with open(os.path.join(folder, f), encoding="utf-8") as fh:
            parts.append(fh.read())
    with open(target, "x", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
    return target


def check_inputs(row, path):
    """The number of foreign keys; stops when a name or a key is not read."""
    with open(path, encoding="utf-8") as fh:
        ddl = re.sub(r"(?s)\$(\w*)\$.*?\$\1\$", "", strip_block_comments(fh.read()))
    declared = len(re.findall(r"(?i)\bREFERENCES\b", ddl))
    schema, procs, _ = load(path, "I")
    _, _, locks = load(path, "M")
    names = {p.name.split(".")[-1].lower() for p in procs}
    problems = [f"procedure {n} not found" for n in (row["first"], row["second"]) if n.lower() not in names]
    old = [(fk.child, fk.parent) for fk in schema.fks] if schema else []
    new = [(fk.child, fk.parent) for fk in locks.fks]
    if not declared == len(old) == len(new) or sorted(old) != sorted(new):
        problems.append(f"foreign keys: {declared} declared, mode I reads {sorted(old)}, mode M reads {sorted(new)}")
    if locks.unread:
        print(f"note {row['case']}: {locks.unread}")
    return declared, problems


def cycle_text(chain):
    return " ; ".join(map(edge_text, chain))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("outdir")
    ap.add_argument("--repeats", type=int, default=20)
    ap.add_argument("--modes", default="EIM", help="EI when M is not reported")
    ap.add_argument("--check-only", action="store_true", help="read the inputs, analyse nothing")
    a = ap.parse_args()
    if a.repeats < 1 or not a.modes or set(a.modes) - set("EIM"):
        sys.exit("--repeats must be at least 1 and --modes a part of EIM")
    out_csv, out_json = (os.path.join(a.outdir, "ablation_kst" + e) for e in (".csv", ".json"))
    for f in (out_csv, out_json):
        if os.path.exists(f):
            sys.exit(f"refusing to overwrite {f}")
    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    rows = read_manifest(a.manifest)
    folder = os.path.dirname(os.path.abspath(a.manifest))
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        paths, keys, problems = {}, {}, []
        for r in rows:
            paths[r["case"]] = join_sources(r, folder, tmp)
            keys[r["case"]], bad = check_inputs(r, paths[r["case"]])
            problems += [f"{r['case']}: {b}" for b in bad]
        if problems:
            sys.exit("inputs not read completely, nothing was measured:\n  " + "\n  ".join(problems))
        if a.check_only:
            print(f"inputs read completely: {len(rows)} rows, {sum(keys.values())} foreign keys in all; nothing was analysed")
            return
        for r in rows:
            args = (paths[r["case"]], r["first"], r["second"])
            reports = {m: analyse_pair(*args, m) for m in a.modes}
            times = {m: [] for m in a.modes}
            for _ in range(a.repeats):
                for m in a.modes:
                    t0 = time.perf_counter_ns()
                    again = analyse_pair(*args, m)
                    times[m].append((time.perf_counter_ns() - t0) / 1e6)
                    if again != reports[m]:
                        sys.exit(f"{r['case']} mode {m}: two runs gave different reports, nothing was written")
            for m in a.modes:
                results.append({**{c: r[c] for c in COLUMNS}, "mode": m, **reports[m],
                                "foreign_keys_declared": keys[r["case"]],
                                "time_ms_median": statistics.median(times[m]), "time_ms_all": times[m]})
    inputs = sorted({f for r in rows for f in source_files(r)})
    record = {"started": started, "finished": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
              "python": platform.python_version(), "platform": platform.platform(),
              "sqlglot": sqlglot.__version__, "networkx": networkx.__version__, "repeats": a.repeats,
              "manifest_sha256": sha(a.manifest),
              "input_sha256": {f: sha(os.path.join(folder, f)) for f in inputs},
              "code_sha256": {f: sha(os.path.join(HERE, f)) for f in CODE}, "results": results}
    os.makedirs(a.outdir, exist_ok=True)
    with open(out_json, "x", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    with open(out_csv, "x", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["case", "kind", "base", "first", "second", "expected", "mode", "warned", "deferred_only",
                    "cycles", "swaps", "deferred", "not_read", "columns_unknown", "swaps_of_one_procedure",
                    "foreign_keys", "triggers", "time_ms_median", "time_ms_all"])
        for x in results:
            def text(items):
                return " || ".join(i if isinstance(i, str) else cycle_text(i) for i in items)
            w.writerow([x["case"], x["kind"], x["base"], x["first"], x["second"], x["expected"], x["mode"],
                        "yes" if x["warned"] else "no", "yes" if x["deferred_only"] else "no",
                        text(x["cycles"]), text(x["swaps"]), text(x["deferred"]), " || ".join(x["unread"]), " || ".join(x["columns_unknown"]),
                        text(x["swaps_of_one_procedure"]), x["foreign_keys"], x["triggers"],
                        f"{x['time_ms_median']:.3f}", ";".join(f"{t:.3f}" for t in x["time_ms_all"])])
    print(f"{'case':<28}{'expected':<14}" + "".join(f"{m:<8}" for m in a.modes))
    for r in rows:
        mine = {x["mode"]: x for x in results if x["case"] == r["case"]}
        print(f"{r['case']:<28}{r['expected']:<14}" + "".join(
            f"{'warned' if mine[m]['warned'] else 'defer' if mine[m]['deferred_only'] else '-':<8}" for m in a.modes))
    for kind in ("deadlock", "control", "tpcc"):
        n = sum(r["kind"] == kind for r in rows)
        if n:
            print(f"{kind}: " + ", ".join(
                f"{m} warned on {sum(x['warned'] for x in results if x['kind'] == kind and x['mode'] == m)} of {n}"
                for m in a.modes))
    print(f"wrote {out_csv} and {out_json}")


if __name__ == "__main__":
    main()
