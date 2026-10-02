#!/usr/bin/env python3
"""gen_corpus.py — deterministic corpus generator (PREREG P2 §1, wave system).

Rule of the program: no inline steps — this script IS the reproducible record.
Base scenarios = hand-authored fixtures in corpus_pg/ (+xobj, +new_checks),
declared as such. Every VARIANT is generated here from a base via
LABEL-PRESERVING transforms, keyed by a fixed seed:

  T_rename : seeded identifier renaming (tables/procs/vars) — pure alpha-renaming
  T_bury   : wrap the risky statement region in IF <always-true-looking> THEN
             (control-flow burial; predicate references a declared constant so
             reachability is unchanged)
  T_nest   : add BEGIN...END nesting depth around the body (depth 2)

Variant chain per case is recorded in results/corpus_manifest.csv:
  case_id, base_file, proc, risk, subtype, transforms, seed
Wave-1 = base + 5 variants/base-proc (chains drawn deterministically).

Usage: python3 gen_corpus.py --wave 1 [--out corpus_gen] [--seed 20260813]
"""
from __future__ import annotations
import argparse
import csv
import itertools
import os
import random
import re

BASES = ["corpus_pg", os.path.join("corpus_pg", "xobj"),
         os.path.join("corpus_pg", "new_checks")]

WORDS = ["fox", "lynx", "orca", "ibis", "kudu", "vole", "tern", "moth",
         "pika", "wren", "newt", "toad"]

# identifiers we must NOT rename (SQL/PLpgSQL keywords handled by regex shape;
# these are semantic anchors used by analyzers' dialect hooks)
PROTECT = {"record", "refcursor", "trigger", "void", "int", "text", "serial",
           "numeric", "boolean", "true", "false"}


def parse_cases(fp):
    """Yield (meta, full_text) per file; meta from -- headers (first proc's)."""
    raw = open(fp).read()
    metas = []
    cur = {}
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


def rename_map(text, rng):
    """Seeded alpha-renaming over user identifiers (tables, procs, columns kept
    stable enough: we rename only CREATE'd object names + declared vars to keep
    label preservation trivially auditable)."""
    names = set()
    for m in re.finditer(r"(?i)CREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|PROCEDURE|FUNCTION|TRIGGER)\s+([a-z_][\w]*)", text):
        names.add(m.group(1))
    for m in re.finditer(r"(?im)^\s*([a-z_][\w]*)\s+(?:record|refcursor|int|text|numeric)\s*;", text):
        names.add(m.group(1))
    names -= PROTECT
    mapping = {}
    pool = rng.sample(WORDS, k=min(len(WORDS), max(1, len(names))))
    for i, n in enumerate(sorted(names)):
        mapping[n] = f"{pool[i % len(pool)]}_{n}"
    return mapping


def t_rename(text, rng):
    mp = rename_map(text, rng)
    for old, new in sorted(mp.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"\b{re.escape(old)}\b", new, text)
    return text, "rename"


def t_bury(text, rng):
    """Wrap each proc body's statements after BEGIN in IF guard THEN ... END IF.
    Guard uses 1 = 1 comparison via declared constant — reachability unchanged."""
    def wrap(m):
        head, body, tail = m.group(1), m.group(2), m.group(3)
        return (head + "\nBEGIN\n  IF 1 = 1 THEN\n" + body.strip("\n")
                + "\n  END IF;\n" + tail)
    out = re.sub(r"(?is)(AS\s*\$\$.*?)\bBEGIN\b(.*?)(\bEND\s*;\s*\$\$)",
                 wrap, text)
    return out, "bury"


def t_nest(text, rng):
    def wrap(m):
        head, body, tail = m.group(1), m.group(2), m.group(3)
        return head + "\nBEGIN\n  BEGIN\n" + body.strip("\n") + "\n  END;\n" + tail
    out = re.sub(r"(?is)(AS\s*\$\$.*?)\bBEGIN\b(.*?)(\bEND\s*;\s*\$\$)",
                 wrap, text)
    return out, "nest"


TRANSFORMS = [t_rename, t_bury, t_nest]


def chains_for_wave(wave):
    """Deterministic transform chains: wave-1 = 5 variants/base."""
    singles = [[t] for t in TRANSFORMS]
    pairs = [list(c) for c in itertools.combinations(TRANSFORMS, 2)]
    if wave == 1:
        return singles + pairs[:2]           # 5 variants
    return singles + pairs + [[t_rename, t_bury, t_nest]]   # wave-2 = 7


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wave", type=int, default=1)
    ap.add_argument("--out", default="corpus_gen")
    ap.add_argument("--seed", type=int, default=20260813)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    os.makedirs("results", exist_ok=True)
    rows = []
    n_files = 0
    for d in BASES:
        for fname in sorted(os.listdir(d)):
            if not fname.endswith(".sql"):
                continue
            fp = os.path.join(d, fname)
            metas, raw = parse_cases(fp)
            base_id = os.path.splitext(fname)[0]
            # base itself is part of the corpus (copied for a self-contained set)
            out0 = os.path.join(a.out, f"{base_id}__base.sql")
            open(out0, "w").write(raw)
            rows.append({"case_id": f"{base_id}__base", "base_file": fp,
                         "risk": metas[0].get("RISK", "?") if metas else "?",
                         "subtype": metas[0].get("SUBTYPE", "?") if metas else "?",
                         "transforms": "none", "seed": a.seed})
            n_files += 1
            for vi, chain in enumerate(chains_for_wave(a.wave), start=1):
                rng = random.Random(f"{a.seed}:{base_id}:{vi}")   # str seed: stable across Python versions
                text = raw
                applied = []
                for t in chain:
                    text, nm = t(text, rng)
                    applied.append(nm)
                cid = f"{base_id}__v{vi}_{'_'.join(applied)}"
                open(os.path.join(a.out, cid + ".sql"), "w").write(text)
                rows.append({"case_id": cid, "base_file": fp,
                             "risk": metas[0].get("RISK", "?") if metas else "?",
                             "subtype": metas[0].get("SUBTYPE", "?") if metas else "?",
                             "transforms": "+".join(applied), "seed": a.seed})
                n_files += 1
    with open(os.path.join("results", "corpus_manifest.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"[gen] wave-{a.wave}: {n_files} files -> {a.out}/ "
          f"(manifest: results/corpus_manifest.csv, seed={a.seed})")


if __name__ == "__main__":
    main()
