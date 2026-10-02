#!/usr/bin/env python3
"""scorer.py — P2 benchmark scorer (prereg D2 measurement layer).

Reuses sanity_gate.collect_findings as the single definition of "detected",
then records what the gate discards: per-proc TP/FN/TN/FP, extra co-flags,
and the oracle join.

Reads : results/corpus_manifest.csv, corpus files, results/oracle_labels.csv
Writes: results/detections.csv  (long: one row per proc)
        results/benchmark.csv   (aggregate: category x transform)
Prints: paper-ready pivot (rows=category, cols=transform).

Usage: python3 scorer.py [--corpus corpus_gen]
"""
from __future__ import annotations
import argparse
import csv
import os
from collections import defaultdict

from sanity_gate import collect_findings, SEMANTIC

CANON = ["none", "rename", "bury", "nest", "rename+bury", "rename+nest",
         "bury+nest", "rename+bury+nest"]


def transform_order(seen):
    """Pivot columns from the data, canonical order first (wave-agnostic)."""
    return [t for t in CANON if t in seen] + sorted(t for t in seen if t not in CANON)


def load_oracle(path="results/oracle_labels.csv"):
    if not os.path.exists(path):
        return {}
    return {r["case_id"]: r["confirmed"]
            for r in csv.DictReader(open(path, encoding="utf-8"))}


def classify(meta, risks):
    """Mirror sanity_gate semantics exactly; return (expected, outcome, det, extra)."""
    risk, sub = meta.get("RISK", "none"), meta.get("SUBTYPE", "")
    det = sorted({r["type"] for r in risks if r["verdict"] == "RISK"})
    defer = sorted({r["type"] for r in risks if r["verdict"] == "DEFER_LLM"})
    if risk == "none":
        return "none", ("TN" if not det else "FP"), det, []
    if f"{risk}:{sub}" in SEMANTIC:
        ok = risk in defer and risk not in det
        return f"{risk}:{sub}", ("SEM_OK" if ok else "SEM_MISS"), det, \
            [t for t in det if t != risk]
    ok = risk in det
    return f"{risk}:{sub}", ("TP" if ok else "FN"), det, [t for t in det if t != risk]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus_gen")
    ap.add_argument("--manifest", default="results/corpus_manifest.csv")
    a = ap.parse_args()

    oracle = load_oracle()
    manifest = list(csv.DictReader(open(a.manifest, encoding="utf-8")))

    det_rows = []
    agg = defaultdict(lambda: {"n": 0, "tp": 0, "fn": 0, "fp": 0, "tn": 0,
                               "sem_ok": 0, "sem_miss": 0,
                               "oracle_n": 0, "oracle_ok": 0})
    for m in manifest:
        cid = m["case_id"]
        base = cid.rsplit("__", 1)[0]
        tf = m["transforms"]
        path = os.path.join(a.corpus, cid + ".sql")
        metas, found = collect_findings(path)
        orc = oracle.get(cid, "")
        for pm in [x for x in metas if "PROC" in x]:
            pname = pm["PROC"]
            expected, outcome, det, extra = classify(pm, found.get(pname, []))
            cat = expected if expected != "none" else "control"
            key = (cat, tf)
            g = agg[key]
            g["n"] += 1
            g[{"TP": "tp", "FN": "fn", "FP": "fp", "TN": "tn",
               "SEM_OK": "sem_ok", "SEM_MISS": "sem_miss"}[outcome]] += 1
            if orc and expected != "none":
                g["oracle_n"] += 1
                g["oracle_ok"] += (orc == "True")
            det_rows.append({"case_id": cid, "base": base, "category": cat,
                             "transform": tf, "proc": pname,
                             "expected": expected, "outcome": outcome,
                             "detected": ";".join(det),
                             "extra": ";".join(extra), "oracle": orc})

    os.makedirs("results", exist_ok=True)
    with open("results/detections.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(det_rows[0]))
        w.writeheader(); w.writerows(det_rows)

    with open("results/benchmark.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["category", "transform", "n", "tp", "fn", "fp", "tn",
                    "sem_ok", "sem_miss", "recall", "fp_rate",
                    "oracle_n", "oracle_ok"])
        for (cat, tf) in sorted(agg):
            g = agg[(cat, tf)]
            pos = g["tp"] + g["fn"]
            rec = f"{g['tp']/pos:.3f}" if pos else ""
            fpr = f"{g['fp']/g['n']:.3f}" if cat == "control" else ""
            w.writerow([cat, tf, g["n"], g["tp"], g["fn"], g["fp"], g["tn"],
                        g["sem_ok"], g["sem_miss"], rec, fpr,
                        g["oracle_n"], g["oracle_ok"]])

    cats = sorted({c for c, _ in agg})
    tfs = transform_order({t for _, t in agg})
    print(f"{'category':<34}" + "".join(f"{t:>13}" for t in tfs)
          + f"{'oracle':>10}")
    print("-" * (34 + 13 * len(tfs) + 10))
    for c in cats:
        cells = []
        on = ok = 0
        for t in tfs:
            g = agg.get((c, t))
            if not g:
                cells.append(f"{'-':>13}"); continue
            if c == "control":
                cells.append(f"{g['fp']}/{g['n']} FP".rjust(13))
            elif g["sem_ok"] + g["sem_miss"]:
                cells.append(f"{g['sem_ok']}/{g['n']} defer".rjust(13))
            else:
                cells.append(f"{g['tp']}/{g['n']}".rjust(13))
            on += g["oracle_n"]; ok += g["oracle_ok"]
        orc = f"{ok}/{on}" if on else "-"
        print(f"{c:<34}" + "".join(cells) + f"{orc:>10}")
    print("\n[scorer] wrote results/detections.csv, results/benchmark.csv")


if __name__ == "__main__":
    main()
