#!/usr/bin/env python3
"""scan_real.py — exploratory analyzer scan over corpus_real (no ground truth,
no gate semantics). Emits results/real_scan_<set>.csv: one row per finding.
Usage: python3 scan_real.py [--set tpcc_pg]
"""
import argparse, csv, glob, os
from frontend import frontend_pg, frontend_tsql
from analyzers import analyze_proc
from analyzers.analyzers import deadlock_scan, deadlock_risks_for

ap = argparse.ArgumentParser()
ap.add_argument("--set", default="tpcc_pg")
ap.add_argument("--dialect", choices=["pg", "tsql"], default="pg")
a = ap.parse_args()
FE = frontend_pg if a.dialect == "pg" else frontend_tsql

files = sorted(glob.glob(os.path.join("corpus_real", a.set, "*.sql")))
allp = []
for f in files:
    for p in FE.load_file(f):
        allp.append((f, p))

wf, cycles = deadlock_scan([p for _, p in allp])
rows = []
for f, p in allp:
    rs = analyze_proc(p, FE.Dialect) + deadlock_risks_for(p, wf, cycles)
    hit = False
    for r in rs:
        if r["verdict"] in ("RISK", "DEFER_LLM"):
            hit = True
            rows.append({"file": os.path.basename(f), "proc": p.name,
                         "type": r["type"], "verdict": r["verdict"]})
    if not hit:
        rows.append({"file": os.path.basename(f), "proc": p.name,
                     "type": "", "verdict": "clean"})

out = os.path.join("results", f"real_scan_{a.set}.csv")
os.makedirs("results", exist_ok=True)
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["file", "proc", "type", "verdict"])
    w.writeheader(); w.writerows(rows)
print(f"[scan_real] {len(allp)} procs, {sum(1 for r in rows if r['verdict']!='clean')} findings -> {out}")
for r in rows:
    print(f"  {r['file']:16} {r['proc']:10} {r['type'] or '-':18} {r['verdict']}")
