#!/usr/bin/env python3
"""proof_old_files.py — the three modes on the 120 files of the accepted version.

Usage: python3 -B proof_old_files.py OUTDIR
Writes OUTDIR/detections_<mode>.csv in the format of results/detections.csv and
OUTDIR/compare.txt. The committed files in results/ are read, never written.
"""
import csv
import io
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sanity_gate import collect_findings          # noqa: E402
from scorer import classify, load_oracle           # noqa: E402


def rows(mode):
    oracle = load_oracle(os.path.join(HERE, "results", "oracle_labels.csv"))
    out, defers = [], []
    with open(os.path.join(HERE, "results", "corpus_manifest.csv"), encoding="utf-8") as fh:
        manifest = list(csv.DictReader(fh))
    for m in manifest:
        cid = m["case_id"]
        metas, found = collect_findings(os.path.join(HERE, "corpus_gen", cid + ".sql"), mode)
        for pm in [x for x in metas if "PROC" in x]:
            risks = found.get(pm["PROC"], [])
            expected, outcome, det, extra = classify(pm, risks)
            out.append({"case_id": cid, "base": cid.rsplit("__", 1)[0],
                        "category": expected if expected != "none" else "control",
                        "transform": m["transforms"], "proc": pm["PROC"], "expected": expected,
                        "outcome": outcome, "detected": ";".join(det), "extra": ";".join(extra),
                        "oracle": oracle.get(cid, "")})
            defers += [(cid, pm["PROC"], r["detail"]) for r in risks if r["verdict"] == "DEFER"]
    return out, defers


def as_csv(rs):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=list(rs[0]))
    w.writeheader()
    w.writerows(rs)
    return buf.getvalue().encode("utf-8")


def main(outdir):
    os.makedirs(outdir)
    with open(os.path.join(HERE, "results", "detections.csv"), "rb") as fh:
        committed = fh.read()
    old = list(csv.DictReader(io.StringIO(committed.decode("utf-8"), newline="")))
    lines = []
    for mode in "EIM":
        rs, defers = rows(mode)
        data = as_csv(rs)
        with open(os.path.join(outdir, f"detections_{mode}.csv"), "wb") as fh:
            fh.write(data)
        diff = [(a, b) for a, b in zip(old, rs) if a != b]
        lines.append(f"mode {mode}: {len(rs)} labels, byte-identical to results/detections.csv: "
                     f"{data == committed}; labels that differ: {len(diff)}; "
                     f"files that differ: {len({a['case_id'] for a, _ in diff})}; outcomes {dict(Counter(r['outcome'] for r in rs))}")
        for (base, was, now), n in sorted(Counter(
                (a["base"], f"{a['outcome']} [{a['detected']}] extra [{a['extra']}]", f"{b['outcome']} [{b['detected']}] extra [{b['extra']}]") for a, b in diff).items()):
            lines.append(f"    {base}: {was} -> {now}  ({n} labels)")
        for (base, why), n in sorted(Counter((c.rsplit("__", 1)[0], d) for c, _, d in defers).items())[:60]:
            lines.append(f"    DEFER {base}: {why[:300]}  ({n} labels)")
    text = "\n".join(lines) + "\n"
    with open(os.path.join(outdir, "compare.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1])
