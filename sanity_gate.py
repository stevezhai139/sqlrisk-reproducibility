#!/usr/bin/env python3
"""sanity_gate.py — PREREG P2 sanity gate over the generated corpus.

Gate (locked in prereg): recall = 1.0 on BASE+VARIANT positives of every
structurally decidable type (lower = generator or analyzer bug, fix before any
benchmark run) · semantic types must route DEFER_LLM · controls/twins = zero
RISK verdicts. Reads results/corpus_manifest.csv; per-proc ground truth from
the -- PROC/RISK/SUBTYPE headers (file order = frontend proc order).

Usage: python3 sanity_gate.py [--corpus corpus_gen]
Exit 0 = gate passed; 1 = failures (listed).
"""
from __future__ import annotations
import argparse
import os
import re
import sys

from analyzers import analyze_proc
from analyzers.analyzers import deadlock_scan, deadlock_risks_for
from analyzers.implicit import (implicit_deadlock_risks, trigger_cascade_risks,
                                swap_instance_deadlock_risks)
from frontend import frontend_pg, schema_pg

SEMANTIC = {"non_termination:semantic"}


def per_proc_meta(path):
    metas, _ = _headers(path)
    return metas


def _headers(path):
    raw = open(path).read()
    metas, cur = [], {}
    for ln in raw.splitlines():
        m = re.match(r"\s*--\s*(PROC|RISK|SUBTYPE):\s*(.+)", ln)
        if m:
            if m.group(1) == "PROC" and cur:
                metas.append(cur)
                cur = {}
            cur[m.group(1)] = m.group(2).strip()
    if cur:
        metas.append(cur)
    return metas, raw


def collect_findings(path, mode="I"):
    """Shared harness core: per-proc metas + full findings dict (name -> risks).
    Single source of truth for 'detected' — used by the gate AND scorer.py.
    mode: E, I (default, the accepted version) or M, see analyzers/modes.py."""
    metas, raw = _headers(path)
    if mode != "I":
        return metas, _findings_e_or_m(path, mode)
    has_schema = bool(re.search(r"(?i)CREATE\s+(TABLE|TRIGGER)", raw))
    if has_schema:
        schema, procs = schema_pg.load_case(path)
    else:
        schema, procs = None, frontend_pg.load_file(path)

    found = {}
    for p in procs:
        found[p.name.split(".")[-1]] = (analyze_proc(p, frontend_pg.Dialect)
                                        + swap_instance_deadlock_risks(p, schema))
    if schema is not None:
        risks_by, _ = implicit_deadlock_risks(procs, schema)
        for name, rs in risks_by.items():
            found.setdefault(name.split(".")[-1], []).extend(rs)
        casc, _ = trigger_cascade_risks(schema)
        if casc:
            for p in procs:          # cascade attributed at file level -> all procs
                found[p.name.split(".")[-1]].extend(casc)
    else:
        wf, cycles = deadlock_scan(procs)
        for p in procs:
            found[p.name.split(".")[-1]].extend(deadlock_risks_for(p, wf, cycles))
    return metas, found


def _findings_e_or_m(path, mode):
    """E and M with the same other checks as I. The trigger-cascade check stays
    on in E: it is about termination, not about locks."""
    from analyzers import modes
    schema, procs, locks = modes.load(path, mode)
    found = {p.name.split(".")[-1]: analyze_proc(p, frontend_pg.Dialect, mode == "M") for p in procs}
    if mode == "M":
        for name, rs in modes.deadlock_findings_m(procs, locks).items():
            found[name.split(".")[-1]].extend(rs)
    else:
        wf, cycles = deadlock_scan(procs)
        for p in procs:
            found[p.name.split(".")[-1]].extend(swap_instance_deadlock_risks(p, None)
                                                + deadlock_risks_for(p, wf, cycles))
    for c in trigger_cascade_risks(schema)[0] if schema is not None else []:
        for p in procs:
            found[p.name.split(".")[-1]].append(c)
    return found


def evaluate_file(path):
    """Return list of (proc, risk, subtype, ok, detail)."""
    metas, found = collect_findings(path)

    results = []
    by_order = [m for m in metas if "PROC" in m]
    for m in by_order:
        pname = m["PROC"]
        risk, sub = m.get("RISK", "none"), m.get("SUBTYPE", "")
        rs = found.get(pname, [])
        if risk in ("none",):
            ok = not any(r["verdict"] == "RISK" for r in rs)
            detail = "" if ok else f"FP: {[r['type'] for r in rs if r['verdict']=='RISK']}"
        elif f"{risk}:{sub}" in SEMANTIC:
            ok = any(r["type"] == risk and r["verdict"] == "DEFER_LLM" for r in rs) and \
                 not any(r["type"] == risk and r["verdict"] == "RISK" for r in rs)
            detail = "" if ok else "semantic case not routed DEFER_LLM"
        else:
            ok = any(r["type"] == risk and r["verdict"] == "RISK" for r in rs)
            detail = "" if ok else f"MISS: expected {risk}, got {[r['type'] for r in rs]}"
        results.append((pname, risk, sub, ok, detail))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus_gen")
    a = ap.parse_args()
    files = sorted(f for f in os.listdir(a.corpus) if f.endswith(".sql"))
    n_ok = n_fail = 0
    fails = []
    per_type = {}
    for fname in files:
        for pname, risk, sub, ok, detail in evaluate_file(os.path.join(a.corpus, fname)):
            key = f"{risk}/{sub}" if risk != "none" else "control"
            t = per_type.setdefault(key, [0, 0])
            if ok:
                n_ok += 1
                t[0] += 1
            else:
                n_fail += 1
                t[1] += 1
                fails.append((fname, pname, detail))
    print(f"{'type':<38}{'pass':>6}{'fail':>6}")
    print("-" * 50)
    for k in sorted(per_type):
        p_, f_ = per_type[k]
        print(f"{k:<38}{p_:>6}{f_:>6}")
    print("-" * 50)
    print(f"TOTAL pass={n_ok} fail={n_fail}  ({len(files)} files)")
    for fname, pname, detail in fails[:20]:
        print(f"  FAIL {fname} :: {pname} :: {detail}")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
