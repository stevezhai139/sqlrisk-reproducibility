#!/usr/bin/env python3
"""make_numbers.py: the values of the official KST run for the paper and the response.

Usage: python3 -I -B make_numbers.py RESULTS_DIR OUT_DIR [--commit-date T] [--partial] [--rehearsal]

RESULTS_DIR  holds the folders of the command sheet: m1_modes (or m1_modes_EI), m1_old_files,
             m2_delayed_a, m2_delayed_b, m2_normal_a, m2_normal_b, m3a_counter, m3b_hold,
             m3c_neword_delivery, m3c_other_pairs and further m3c_* folders. A further folder
             m2_delayed_* is read as the repetition with the pause of 0.2 s (amendment, section 7).
OUT_DIR      receives numbers.tex, numbers.json and check.txt; existing files are not overwritten.
--commit-date  time of the commit that holds the amendment, as "git log -1 --format=%cI" prints it;
             gives the name commit.date and must lie before every run
--partial    a missing folder leaves its names undefined; they are listed in check.txt
--rehearsal  accepts "serial": true and smaller trial numbers; every value gets the letter R

Every live value is computed from summary.json and again from the raw columns of trials.csv, every
answer of the analyzer from ablation_kst.json and again from the cycles in ablation_kst.csv. The
script stops when the two differ, and writes nothing. Standard library only.
"""
import argparse
import csv
import datetime
import json
import math
import os
import random
import re
import statistics
import sys
from collections import Counter

SEED, PAUSE, LONG_PAUSE, BLOCK, MIN_OVERLAP = 20261220, 0.05, 0.2, 100, 0.2
BASE = ["p2", "p7", "p14", "p15"]
CONTROLS = {"n1": "p7", "n2": "p7", "n3": "p7", "n4": "p15", "n5": "p2", "n6": "p14"}
CALLS = {"p2": ("p2a_transfer_funds", "p2b_post_interest"), "p7": ("p7a_place_order", "p7b_restock_and_purge"),
         "p14": ("p14a_log_teaching", "p14b_migrate_identity"), "p15": ("p15_swap_course", "p15_swap_course"),
         "h1": ("h1a_transfer_funds", "h1b_post_interest"), "n1": ("n1a_place_order", "n1b_purge_and_restock"),
         "n2": ("n2a_place_order", "n2b_restock_and_credit"), "n3": ("n3a_change_quantity", "n3b_restock_and_purge"),
         "n4": ("n4_swap_course", "n4_swap_course"), "n5": ("n5a_transfer_funds", "n5b_post_interest"),
         "n6": ("n6a_log_teaching", "n6b_change_rank")}
CASES = list(CALLS)
_T = ["NEWORD", "DELIVERY", "PAYMENT", "OSTAT", "SLEV"]
PAIRS = [f"{a}_{b}" for i, a in enumerate(_T) for b in _T[i:]]
NAMED_PAIRS = ["NEWORD_DELIVERY", "NEWORD_PAYMENT", "DELIVERY_PAYMENT", "PAYMENT_PAYMENT"]
CALLS.update({p: tuple(p.split("_")) for p in PAIRS})
KIND = {**{c: "deadlock" for c in BASE + ["h1"]}, **{c: "control" for c in CONTROLS}, **{p: "tpcc" for p in PAIRS}}
EXPECTED_ERROR = {c: {"23503"} for c in ("p7", "p14", "n1", "n3")}
FOLDERS = ["m1_modes", "m1_old_files", "m2_delayed_a", "m2_delayed_b", "m2_normal_a", "m2_normal_b",
           "m3a_counter", "m3b_hold", "m3c_neword_delivery", "m3c_other_pairs"]

# Section 7 of the amendment: the answers of E, I, M. The twelve cells of the old cases were known before.
PREDICTED = {"p2": "W W W", "p7": "-- W W", "p14": "-- W W", "p15": "-- W W", "h1": "-- -- W",
             "n1": "-- -- --", "n2": "-- W --", "n3": "-- W --", "n4": "-- W W", "n5": "W W --", "n6": "-- W --",
             **{p: "-- -- --" for p in PAIRS}, "NEWORD_DELIVERY": "W W W", "NEWORD_PAYMENT": "-- W --",
             "DELIVERY_PAYMENT": "-- W --", "PAYMENT_PAYMENT": "W W --"}
PREDICTED = {c: dict(zip("EIM", v.split())) for c, v in PREDICTED.items()}
TOTALS = {"dead": (1, 4, 5), "ctl": (1, 5, 1), "pair": (2, 4, 1)}

# The decision table of section 7, word for word (test_make_numbers.py compares it with the amendment).
RULES = {
    "more": ("A mode warns on more controls than predicted",
             "the number and the reason for each control; the sentence about the mode is made weaker"),
    "e_finds": ("E also finds p7, p14, p15 or h1",
                "the added locks are less necessary than we claimed; contribution (ii) is reduced by these cases"),
    "m_misses": ("M misses a confirmed deadlock, or answers only DEFER on it",
                 "it stands in the table, and M is not called an improvement without this exception"),
    "control": ("A control deadlocks once, in any trial",
                "our explanation of its locks was wrong; the case is relabelled as a deadlock case, the explanation "
                "is corrected, and a warning on it is no longer called false"),
    "base_low": ("A base case stays below 50 of 100 delayed trials",
                 "the pause becomes 0.2 s, once, for this base case and its controls; if it stays below 50, these "
                 "controls are reported as \"not tested\" in delayed trials"),
    "h1": ("h1 never deadlocks", "h1 leaves the count, four confirmed deadlocks remain, and this is said"),
    "base_normal": ("A base case shows no deadlock in normal trials",
                    "reported; the zero of its controls in normal trials then says little, and this is said"),
    "few459": ("Fewer than 459 valid trials",
               "the number is reported with the rate that it can exclude, 1 − 0.01^(1/n)"),
    "few100": ("Fewer than 100 valid trials in a delayed run or in one direction of the hold test",
               "the number is reported, and the pair is called \"not fully tested\""),
    "3a": ("The check 3a fails", "stop; no number of TPC-C deadlocks is reported, also not a zero"),
    "hold": ("A call waits in the hold test",
             "reported with the table and the tuple address from the error message, which trials.csv keeps; the "
             "sentence \"the two cannot wait for each other\" is dropped; 3c decides"),
    "pair_dead": ("A TPC-C pair deadlocks once",
                  "the warning on this pair was right; the count and the rows are reported. If the cycle has only "
                  "locks that the statements request, we do not claim a deadlock through added locks"),
    "pair_none": ("No TPC-C pair deadlocks",
                  "the warnings are reported as false alarms for these procedures and these trials, with the bound "
                  "of section 6"),
    "each": ("A warning that E gives and I loses, or the reverse, is reported for each pair and never only as a total.", ""),
    "cell": ("H1 is false if any cell differs, but the cells marked † cannot support it. Every difference is reported.", ""),
}


class Stop(Exception):
    """The results cannot be used as they are; nothing is written."""


def need(ok, text):
    if not ok:
        raise Stop(text)


def agree(what, a, b):
    need(a == b, f"{what}: the two calculations differ, {a!r} and {b!r}")


def read_json(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return json.load(fh)


def read_csv(*path):
    with open(os.path.join(*path), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def flag(text, where):
    need(text in ("True", "False"), f"{where}: {text!r} is neither True nor False")
    return text == "True"


# ------------------------------------------------------------------ measurement 1
def read_modes(folder, modes, expected=None):
    """{case: {mode: {"cell", "time", "defer"}}}; expected = {case: (kind, first, second)}."""
    expected = expected or {c: (KIND[c], *CALLS[c]) for c in CASES + PAIRS}
    js, rows = read_json(folder, "ablation_kst.json"), read_csv(folder, "ablation_kst.csv")
    need(js["repeats"] == 20, f"{folder}: {js['repeats']} repetitions, the amendment says 20")
    want = sorted((c, m) for c in expected for m in modes)
    for name, part in (("ablation_kst.json", js["results"]), ("ablation_kst.csv", rows)):
        got = Counter((x["case"], x["mode"]) for x in part)
        need(sorted(got.elements()) == want,
             f"{folder}/{name}: missing {sorted(set(want) - set(got))}, not expected {sorted(set(got) - set(want))}, "
             f"more than once {sorted(k for k, n in got.items() if n > 1)}")
    out, raw = {c: {} for c in expected}, {(r["case"], r["mode"]): r for r in rows}
    for x in js["results"]:
        c, m = x["case"], x["mode"]
        r, where = raw[c, m], f"{folder}, {c} mode {m}"
        for source in (x, r):
            need((source["kind"], source["first"], source["second"]) == expected[c], f"{where}: other kind or procedures")
        cell = "W" if x["warned"] else "D" if x["deferred_only"] else "--"
        agree(f"{where}, answer", cell, "W" if r["cycles"] or r["swaps"] else "D" if r["deferred"] or r["not_read"] else "--")
        agree(f"{where}, columns warned and deferred_only", cell,
              "W" if r["warned"] == "yes" else "D" if r["deferred_only"] == "yes" else "--")
        times = [float(t) for t in r["time_ms_all"].split(";")]
        need(len(times) == len(x["time_ms_all"]) == 20, f"{where}: not 20 times")
        need(abs(statistics.median(times) - x["time_ms_median"]) <= 0.0011, f"{where}: the two medians of the time differ")
        out[c][m] = {"cell": cell, "time": x["time_ms_median"], "time2": statistics.median(times),
                     "why": r["deferred"] or r["not_read"]}
    return out, js


def read_old_files(folder):
    """Labels of the 120 old files on which M gives the outcome of I, and all labels."""
    i, m = (read_csv(folder, f"detections_{x}.csv") for x in "IM")
    key = [(r["case_id"], r["proc"]) for r in i]
    need(key == [(r["case_id"], r["proc"]) for r in m] and len(set(key)) == len(key), f"{folder}: labels of I and M differ")
    need(len({r["case_id"] for r in i}) == 120, f"{folder}: not 120 files")
    same = sum(a["outcome"] == b["outcome"] for a, b in zip(i, m))
    with open(os.path.join(folder, "compare.txt"), encoding="utf-8") as fh:
        text = fh.read()
    part = re.split(r"(?m)^mode ", text)[1:]
    need([p[0] for p in part] == list("EIM"), f"{folder}/compare.txt: modes not complete")
    need("byte-identical to results/detections.csv: True" in part[1],
         f"{folder}: mode I does not give the published results")
    total = int(re.match(r"M: (\d+) labels", part[2]).group(1))
    changed = sum(int(n) for a, b, n in re.findall(r"(?m)^    (?!DEFER)\S+: (\w+) \[.*? -> (\w+) \[.*\((\d+) labels\)$", part[2])
                  if a != b)
    agree(f"{folder}, labels with the same outcome", (same, len(i)), (total - changed, total))
    return same, len(i)


# ------------------------------------------------------------------ measurements 2 and 3
def read_run(folder, rehearsal):
    for f in ("run.json", "summary.json", "trials.csv"):
        need(os.path.exists(os.path.join(folder, f)), f"{folder}: {f} is missing, the run did not end")
    meta = read_json(folder, "run.json")
    need(meta["finished"], f"{folder}: the run did not end")
    need(meta["seed"] == SEED, f"{folder}: seed {meta['seed']}, the amendment says {SEED}")
    need(rehearsal or meta["serial"] is False, f"{folder}: \"serial\" is {meta['serial']}, this is a rehearsal and no result")
    need(meta["server_version"].startswith("PostgreSQL 16.9 "), f"{folder}: {meta['server_version']}")
    need(rehearsal or meta["connection"]["port"] == "5441", f"{folder}: port {meta['connection']['port']}, the amendment says 5441")
    return meta, read_json(folder, "summary.json"), read_csv(folder, "trials.csv")


def check_trial(r, where, serial):
    """Recompute from the raw columns what the runner wrote: overlap and hit."""
    s0, e0, s1, e1 = (float(r[k]) for k in ("start0_ms", "end0_ms", "start1_ms", "end1_ms"))
    overlap = float(r["overlap_ms"])
    need(abs(min(e0, e1) - max(s0, s1) - overlap) < 0.0021, f"{where}: overlap_ms does not follow from the times")
    need(not serial or overlap < 0, f"{where}: two calls overlap in a rehearsal")
    client = "40P01" in (r["state0"], r["state1"])
    server = int(r["deadlocks_after"]) > int(r["deadlocks_before"])
    for name, value in (("hit_client", client), ("hit_counter", server), ("hit", client or server)):
        agree(f"{where}, {name}", value, flag(r[name], where))
    return overlap, client, server


def count_trials(rows, case, protocol, where, serial, block):
    """The numbers of one case or pair, from trials.csv only."""
    s = Counter()
    s.update(trials=0, hits=0, hits_client=0, hits_counter=0, unexpected=0, overlapped=0, valid=0, short=0)
    states, strange, details = Counter(), Counter(), []
    rng = random.Random(f"{SEED}:{case}:{protocol}")
    need([int(r["trial"]) for r in rows] == list(range(len(rows))), f"{where}: the trial numbers are not 0, 1, 2 ...")
    for n, r in enumerate(rows):
        at = f"{where}, trial {n}"
        need((r["first"], r["second"]) == CALLS[case] and int(r["block"]) == n // block, f"{at}: other procedures or block")
        if protocol != "pairs":                     # the delays follow from the seed alone
            for k in "01":
                need(abs(float(r[f"delay{k}_ms"]) - rng.uniform(0, 0.020) * 1000) < 0.00051, f"{at}: delay{k} does not follow from the seed")
        overlap, client, server = check_trial(r, at, serial)
        pair = (r["state0"], r["state1"])
        other = [x for x in pair if x not in {"ok", "40P01"} | EXPECTED_ERROR.get(case, set())]
        meets = overlap >= MIN_OVERLAP
        valid = not other and (protocol != "pairs" or serial or meets)
        agree(f"{at}, valid", valid, flag(r["valid"], at))
        s.update(trials=1, hits=client or server, hits_client=client, hits_counter=server, unexpected=not valid,
                 overlapped=meets, valid=valid, short=not other and not valid)
        states.update(pair)
        strange.update(other)
        if client or server:
            details.append(r["message0"] or r["message1"] or "error caught in the procedure, see the server log")
    return {**s, "states": dict(states), "strange": dict(strange), "details": details}


def compare(where, summary, raw):
    for k in ("trials", "hits", "hits_client", "hits_counter", "unexpected", "overlapped", "valid", "states"):
        if k in summary:
            agree(f"{where}, {k}", summary[k], raw[k])


def split_rows(rows, where):
    """Rows per case; a case whose rows do not stand together was run twice."""
    out, last = {}, None
    for r in rows:
        if r["case"] != last:
            need(r["case"] not in out, f"{where}: {r['case']} appears twice")
            out[r["case"]], last = [], r["case"]
        out[r["case"]].append(r)
    return out


def read_cases(folder, protocol, pause, rehearsal, trials):
    meta, summary, rows = read_run(folder, rehearsal)
    p = meta["parameters"]
    need(p["protocol"] == protocol and p["pause"] == pause and (rehearsal or p["trials"] == trials),
         f"{folder}: protocol {p['protocol']}, pause {p['pause']}, {p['trials']} trials; "
         f"the amendment says {protocol}, {pause}, {trials}")
    names = [s["case"] for s in summary]
    need(len(set(names)) == len(names), f"{folder}: a case appears twice in summary.json")
    per_case = split_rows(rows, folder)
    agree(f"{folder}, cases", names, list(per_case))
    agree(f"{folder}, cases asked for", p["cases"], names)
    out = {}
    for s in summary:
        c = s["case"]
        need(c in CASES, f"{folder}: unknown case {c}")
        where = f"{folder}, {c}"
        need(s["protocol"] == protocol and s["pause_s"] == pause and s["min_overlap_ms"] == MIN_OVERLAP
             and {r["protocol"] for r in per_case[c]} == {protocol}, f"{where}: other protocol, pause or smallest overlap")
        need(s["one_transaction"] == (c not in ("h1", "n5")), f"{where}: the outer transaction is not as in the amendment")
        raw = count_trials(per_case[c], c, protocol, where, meta["serial"], BLOCK)
        compare(where, s, raw)
        need(raw["trials"] == p["trials"], f"{where}: {raw['trials']} trials, not {p['trials']}")
        out[c] = {**raw, "source": os.path.basename(folder)}
    return out, meta


def read_counter(folder, rehearsal):
    meta, summary, rows = read_run(folder, rehearsal)
    p, s = meta["parameters"], summary["handler"]
    need(p["pause"] == PAUSE and p["hold_trials"] == 10 and (rehearsal or p["trials"] == 100), f"{folder}: other trial numbers {p}")
    live, held = ([r for r in rows if r["protocol"] == x] for x in ("handler", "hold"))
    need(len(live) + len(held) == len(rows) and {r["case"] for r in rows} == {"p2"}, f"{folder}: other rows in trials.csv")
    raw = count_trials(live, "p2", "handler", folder, meta["serial"], BLOCK)
    compare(folder, s, raw)
    need(raw["trials"] == p["trials"], f"{folder}: {raw['trials']} trials, not {p['trials']}")
    need([int(r["trial"]) for r in held] == list(range(10)), f"{folder}: not ten hold trials")
    waits = sum(r["state1"] == "55P03" for r in held)
    agree(f"{folder}, waits", summary["hold_waits"], waits)
    works = raw["hits_client"] == 0 and raw["hits_counter"] >= 50 and waits == 10
    if not rehearsal:
        agree(f"{folder}, verdict", summary["counting_method_works"], works)
    return {**raw, "waits": waits, "works": works}, meta


def read_hold(folder, rehearsal):
    meta, summary, rows = read_run(folder, rehearsal)
    trials = meta["parameters"]["trials_per_direction"]
    need(rehearsal or trials == 100, f"{folder}: {trials} trials per direction, the amendment says 100")
    need([(s["first"], s["second"]) for s in summary] == [("NEWORD", "DELIVERY"), ("DELIVERY", "NEWORD")],
         f"{folder}: the two directions are not complete")
    per_case, out = split_rows(rows, folder), {}
    agree(f"{folder}, directions", [f"{s['first']}_{s['second']}" for s in summary], list(per_case))
    for s in summary:
        name = f"{s['first']}_{s['second']}"
        mine, where = per_case[name], f"{folder}, {name}"
        need([int(r["trial"]) for r in mine] == list(range(len(mine))), f"{where}: the trial numbers are not 0, 1, 2 ...")
        raw = {"trials": len(mine), "valid": 0, "waits": 0, "states": Counter(), "details": [], "undelivered": 0}
        for r in mine:
            valid = r["state0"] == "ok" and r["state1"] in ("ok", "55P03")
            agree(f"{where}, trial {r['trial']}, valid", valid, flag(r["valid"], where))
            raw["valid"] += valid
            raw["states"][f"{r['state0']}/{r['state1']}"] += 1
            raw["undelivered"] += "=False" in (json.loads(r["note"])["probe"] or "")
            if r["state1"] == "55P03":
                raw["waits"] += 1
                raw["details"].append(r["message1"])
        raw["states"] = dict(raw["states"])
        compare(where, s, raw)
        agree(f"{where}, waits", s["waits"], raw["waits"])
        need(raw["valid"] == trials or raw["trials"] == trials * 3 // 2, f"{where}: stopped before the registered number of trials")
        out["ND" if name == "NEWORD_DELIVERY" else "DN"] = raw
    return out, meta


def read_pairs(folder, rehearsal):
    meta, summary, rows = read_run(folder, rehearsal)
    p = meta["parameters"]
    need(p["min_overlap_ms"] == MIN_OVERLAP and (rehearsal or (p["trials"], p["limit"]) == (500, 1500)), f"{folder}: other trial numbers {p}")
    per_case, out = split_rows(rows, folder), {}
    names = [s["case"] for s in summary]
    agree(f"{folder}, pairs", names, list(per_case))
    agree(f"{folder}, pairs asked for", p["pairs"].replace("/", "_").split(","), names)
    for s in summary:
        c = s["case"]
        need(c in PAIRS and {r["protocol"] for r in per_case[c]} == {"pairs"}, f"{folder}: unknown pair or protocol, {c}")
        raw = count_trials(per_case[c], c, "pairs", f"{folder}, {c}", meta["serial"], 500)
        compare(f"{folder}, {c}", s, raw)
        need(raw["valid"] == p["trials"] or raw["trials"] == p["limit"], f"{folder}, {c}: stopped before the registered number of trials")
        raw["undelivered"] = sum(json.loads(r["note"]).get("delivered") is False for r in per_case[c])
        out[c] = {**raw, "source": os.path.basename(folder)}
    return out, meta


# ------------------------------------------------------------------ everything together
def ms(v):
    return f"{v:.1f}" if v >= 1 else f"{v:.2f}"


def ms_up(v):
    """As ms(), but rounded up, for sentences that say "at most"."""
    k = 10 if v >= 1 else 100
    return f"{math.ceil(v * k - 1e-9) / k:.{1 if v >= 1 else 2}f}"


def excluded(n):
    """The smallest rate in percent that n valid trials without a hit exclude at 1%, one decimal, rounded up."""
    return math.ceil(1000 * (1 - 0.01 ** (1 / n))) / 10 if n else 100.0


class Report:
    def __init__(self):
        self.lines, self.rules, self.values, self.missing = [], [], {}, {}

    def say(self, text=""):
        self.lines.append(text)

    def rule(self, key, fact):
        self.rules.append((key, fact))

    def put(self, name, value, source, key):
        need(name not in self.values, f"the name {name} is given twice")
        self.values[name] = (str(value), source, key)

    def leave(self, names, why):
        self.missing.update({n: why for n in names})


def collect(results, partial, rehearsal, commit=None):
    rep = Report()
    have = {f for f in os.listdir(results) if os.path.isdir(os.path.join(results, f))}
    path = lambda f: os.path.join(results, f)
    need(not {"m1_modes", "m1_modes_EI"} <= have, "both m1_modes and m1_modes_EI exist; only one of them can be the official one")
    ei = "m1_modes_EI" in have
    wanted = ["m1_modes_EI" if f == "m1_modes" and ei else f for f in FOLDERS if not (ei and f == "m1_old_files")]
    gone = [f for f in wanted if f not in have]
    need(partial or not gone, f"missing folders: {gone} (--partial leaves their names undefined)")
    more_pairs = sorted(f for f in have if f.startswith("m3c_") and f not in wanted)
    longer = sorted(f for f in have if f.startswith("m2_delayed_") and f not in wanted)
    ignored = sorted(have - set(wanted) - set(more_pairs) - set(longer) - {"m3_load"})
    metas, modes = {}, "EI" if ei else "EIM"

    rep.say("REHEARSAL: nothing in this file is a result" if rehearsal else "Check of the official results against section 7 of the amendment")
    rep.say(f"folder {os.path.abspath(results)}")
    rep.say(f"folders read: {', '.join(f for f in wanted + more_pairs + longer if f in have)}")
    if ignored:
        rep.say(f"folders NOT read: {', '.join(ignored)}")
    if "m3_load" in have:
        x = read_json(path("m3_load"), "summary.json")
        need(x["complete"] is True and x["foreign_keys"] == 10, "m3_load: the TPC-C data are not complete")
        rep.say("m3_load: ten foreign keys, data complete")
    else:
        rep.say("NOTE: m3_load is not there, so nothing here shows that the TPC-C data were complete")

    # measurement 1
    cells = None
    m1 = wanted[0]
    if m1 in have:
        cells, js = read_modes(path(m1), modes)
        metas[m1] = js
        rep.put("has.M", 0 if ei else 1, m1, "folder")
        for c in CASES + PAIRS:
            for m in modes:
                rep.put(f"cell.{c}.{m}", cells[c][m]["cell"], f"{m1}/ablation_kst.csv", "warned, deferred_only")
        for m in modes:
            a, b = (statistics.median(cells[c][m][t] for c in cells) for t in ("time", "time2"))
            need(abs(a - b) <= 0.0011, f"time.{m}: the two calculations differ")
            rep.put(f"time.{m}", ms(a), f"{m1}/ablation_kst.json", "time_ms_median, median over 26 pairs")
        rep.put("time.max", ms_up(max(cells[c][m]["time"] for c in cells for m in modes)), f"{m1}/ablation_kst.json", "time_ms_median, maximum")
    else:
        rep.leave(["has.M", "time.E", "time.I", "time.M", "time.max"] + [f"cell.{c}.{m}" for c in CASES + PAIRS for m in "EIM"], f"{m1} was not run")
    if ei:
        rep.leave(["time.M"] + [f"cell.{c}.M" for c in CASES + PAIRS], "M was not verified in time and is not reported")
    if "m1_old_files" in have and not ei:
        same, labels = read_old_files(path("m1_old_files"))
        rep.put("old.M.same", same, "m1_old_files/detections_M.csv", "outcome, compared with detections_I.csv")
        rep.put("old.labels", labels, "m1_old_files/detections_M.csv", "rows")
    else:
        rep.leave(["old.M.same", "old.labels"], "m1_old_files was not run")

    # measurement 2
    live = {"delayed": {}, "normal": {}, "long": {}}
    for f in [x for x in wanted if x.startswith("m2_") and x in have] + longer:
        kind = "long" if f in longer else "normal" if "normal" in f else "delayed"
        got, metas[f] = read_cases(path(f), "normal" if kind == "normal" else "delayed",
                                   {"normal": 0.0, "delayed": PAUSE, "long": LONG_PAUSE}[kind], rehearsal, 500 if kind == "normal" else 100)
        twice = sorted(set(got) & set(live[kind]))
        need(not twice, f"{f}: {twice} appear in two folders")
        live[kind].update(got)
    for kind in ("delayed", "normal"):
        lost = [c for c in CASES if c not in live[kind]]
        need(partial or not lost, f"{kind} trials: cases {lost} are missing")
        rep.leave([f"{kind}.{c}" for c in lost] + ([f"overlap.{c}" for c in lost] if kind == "normal" else []), "the case was not run")
    for c in CASES:
        for kind, name in (("delayed", "delayed"), ("normal", "normal"), ("long", "delayed02")):
            if c in live[kind]:
                x = live[kind][c]
                rep.put(f"{name}.{c}", x["hits"], f"{x['source']}/trials.csv", "hit")
                if kind == "normal":
                    rep.put(f"overlap.{c}", x["overlapped"], f"{x['source']}/trials.csv", "overlap_ms >= 0.2")
    over = [live["normal"][c]["overlapped"] for c in CONTROLS if c in live["normal"]]
    if len(over) == 6:
        rep.put("overlap.ctl.min", min(over), "m2_normal_a and m2_normal_b", "overlap_ms >= 0.2, smallest of the six controls")
        rep.put("overlap.ctl.max", max(over), "m2_normal_a and m2_normal_b", "overlap_ms >= 0.2, largest of the six controls")
    else:
        rep.leave(["overlap.ctl.min", "overlap.ctl.max"], "not all controls were run")

    # which case counts as what
    hits = {c: sum(live[k][c]["hits"] for k in live if c in live[k]) for c in CASES}
    complete = all(c in live[k] for c in CASES for k in ("delayed", "normal"))
    relabelled = [c for c in CONTROLS if hits[c]]
    # a rehearsal cannot deadlock, so there h1 keeps its place
    deadlocks = BASE + (["h1"] if hits["h1"] or rehearsal else []) + relabelled
    controls = [c for c in CONTROLS if c not in relabelled]
    if complete:
        rep.put("dead.total", len(deadlocks), "m2_*/trials.csv", "cases with a deadlock: " + " ".join(deadlocks))
        rep.put("ctl.total", len(controls), "m2_*/trials.csv", "cases without a deadlock: " + " ".join(controls))
        rep.put("ctl.dead", len(relabelled), "m2_*/trials.csv", "controls with a deadlock: " + (" ".join(relabelled) or "none"))
    else:
        rep.leave(["dead.total", "ctl.total", "ctl.dead"], "not all cases were run")
    groups = {"dead": deadlocks if complete else None, "ctl": controls if complete else None, "pair": PAIRS}
    for g, members in groups.items():
        if cells is None or members is None:
            rep.leave([f"add.{g}"], "not all cases were run or analysed")
        else:
            mine = [c for c in members if cells[c]["I"]["cell"] == "W" != cells[c]["E"]["cell"]]
            rep.put(f"add.{g}", len(mine), f"{m1}/ablation_kst.csv", "warned in I and not in E: " + (" ".join(mine) or "none"))
        for m in "EIM":
            names = [f"{g}.{m}"] + ([f"defer.{g}.{m}"] if m == "M" else [])
            if cells is None or members is None or m not in modes:
                rep.leave(names, "M is not reported" if cells and m not in modes else "not all cases were run or analysed")
                continue
            mine = [c for c in members if cells[c][m]["cell"] == "W"]
            rep.put(names[0], len(mine), f"{m1}/ablation_kst.csv", "warned: " + (" ".join(mine) or "none"))
            if m == "M":
                mine = [c for c in members if cells[c][m]["cell"] == "D"]
                rep.put(names[1], len(mine), f"{m1}/ablation_kst.csv", "deferred_only: " + (" ".join(mine) or "none"))

    # measurement 3
    check = None
    if "m3a_counter" in have:
        check, metas["m3a_counter"] = read_counter(path("m3a_counter"), rehearsal)
        rep.put("counter.hits", check["hits_counter"], "m3a_counter/trials.csv", "hit_counter, protocol handler")
        rep.put("counter.client", check["hits_client"], "m3a_counter/trials.csv", "hit_client, protocol handler")
        rep.put("counter.ok", int(check["works"]), "m3a_counter/trials.csv", "hits >= 50, client 0, waits 10")
        rep.put("counter.waits", check["waits"], "m3a_counter/trials.csv", "state1 = 55P03, protocol hold")
    else:
        rep.leave(["counter.ok", "counter.hits", "counter.client", "counter.waits"], "m3a_counter was not run")
    hold = {}
    if "m3b_hold" in have:
        hold, metas["m3b_hold"] = read_hold(path("m3b_hold"), rehearsal)
        for k, x in hold.items():
            rep.put(f"hold.{k}", x["waits"], "m3b_hold/trials.csv", "state1 = 55P03")
            rep.put(f"holdvalid.{k}", x["valid"], "m3b_hold/trials.csv", "valid")
        rep.put("hold.all", sum(x["waits"] for x in hold.values()), "m3b_hold/trials.csv", "state1 = 55P03, both directions")
    else:
        rep.leave(["hold.all", "hold.ND", "hold.DN", "holdvalid.ND", "holdvalid.DN"], "m3b_hold was not run")
    pairs = {}
    for f in [x for x in wanted if x.startswith("m3c_") and x in have] + more_pairs:
        got, metas[f] = read_pairs(path(f), rehearsal)
        need(not set(got) & set(pairs), f"{f}: {sorted(set(got) & set(pairs))} were run twice")
        pairs.update(got)
    warned = [p for p in PAIRS if cells and any(cells[p][m]["cell"] == "W" for m in modes)]
    if cells:
        rep.put("pairs.warned", len(warned), f"{m1}/ablation_kst.csv", "warned in any mode: " + " ".join(warned))
        not_run = [p for p in warned if p not in pairs]
        rep.put("pairs.notrun", len(not_run), "m3c_*", "warned and not run: " + (" ".join(not_run) or "none"))
    else:
        rep.leave(["pairs.warned", "pairs.notrun"], f"{m1} was not run")
    # Without a working counter no number of TPC-C deadlocks is reported, also not a zero.
    allowed = rehearsal or (check is not None and check["works"])
    if pairs:
        rep.put("pairs.run", len(pairs), "m3c_*/trials.csv", "pairs: " + " ".join(pairs))
        for p, x in pairs.items():
            source = f"{x['source']}/trials.csv"
            rep.put(f"pairvalid.{p}", x["valid"], source, "valid")
            rep.put(f"pairtrials.{p}", x["trials"], source, "rows")
            if allowed:
                rep.put(f"pairdead.{p}", x["hits"], source, "hit")
        if allowed:
            rep.put("pairs.dead", sum(x["hits"] > 0 for x in pairs.values()), "m3c_*/trials.csv", "pairs with a hit")
            zero = [x["valid"] for x in pairs.values() if not x["hits"]]
            rep.put("pairs.validmin", min(x["valid"] for x in pairs.values()), "m3c_*/trials.csv", "smallest number of valid trials")
            if zero:
                rep.put("pairs.excl", f"{excluded(min(zero)):g}", "m3c_*/trials.csv", "1 - 0.01^(1/n) in percent, smallest n of a pair without a deadlock")
        else:
            rep.leave(["pairs.dead", "pairs.validmin"] + [f"pairdead.{p}" for p in pairs], "the check 3a failed or was not run")
    for p in NAMED_PAIRS:
        if p not in pairs:
            rep.leave([f"pairdead.{p}", f"pairvalid.{p}", f"pairtrials.{p}"], "the pair was not run")
    if not pairs:
        rep.leave(["pairs.run", "pairs.dead", "pairs.validmin"], "no pair was run")

    if commit:
        when = datetime.datetime.fromisoformat(commit)
        need(when.tzinfo is not None, f"--commit-date {commit}: no time zone")
        late = sorted(f for f, x in metas.items() if datetime.datetime.fromisoformat(x["started"]) <= when)
        need(not late or rehearsal, f"{late} started before the commit of the amendment at {commit}")
        rep.put("commit.date", f"{when.day} {when:%B %Y}", "git log of the repository", f"given on the command line: {commit}")
    else:
        rep.leave(["commit.date"], "give --commit-date")
    write_check(rep, cells, modes, live, hits, relabelled, complete, check, hold, pairs, warned, metas, rehearsal)
    return rep


def write_check(rep, cells, modes, live, hits, relabelled, complete, check, hold, pairs, warned, metas, rehearsal):
    say, rule = rep.say, rep.rule
    confirmed = lambda c: c in BASE or hits.get(c)
    say("\n== Start and end of the runs")
    time = datetime.datetime.fromisoformat
    for f, x in sorted(metas.items(), key=lambda t: time(t[1]["started"])):
        say(f"{f:<22} {x['started']}  to  {x['finished']}")
    code = {f: x["md5"] for f, x in metas.items() if "md5" in x}
    differ = sorted({k for a in code.values() for k in a if len({b.get(k) for b in code.values()}) > 1})
    say(f"code and cases with the same md5 in all live runs: {'yes' if not differ else 'NO, different: ' + ', '.join(differ)}")
    m1 = next((x for f, x in metas.items() if f.startswith("m1_")), None)
    for f, x in metas.items():
        if f.startswith("m3c_") and m1 and time(x["started"]) < time(m1["finished"]):
            say(f"NOTE: {f} started before measurement 1 had ended, although measurement 1 names the pairs")

    say("\n== H1, warnings (W warning, D only DEFER, -- neither; predicted value in brackets if it differs)")
    wrong = []
    if cells:
        for c in CASES + PAIRS:
            row = []
            for m in modes:
                got, want = cells[c][m]["cell"], PREDICTED[c][m]
                # no prediction was made about DEFER answers of M
                ok = got == want or (m == "M" and got == "D" and want == "--")
                row.append(f"{m} {got:<2}" + ("" if ok else f" (predicted {want})"))
                if ok:
                    continue
                wrong.append((c, m))
                text = f"{c}, mode {m}: {got}, predicted {want}"
                rule("cell", text)
                if c in CONTROLS and got == "W" and c not in relabelled:
                    rule("more", text)
                if m == "E" and got == "W" and c in ("p7", "p14", "p15", "h1"):
                    rule("e_finds", text)
            if "M" in modes and KIND[c] == "deadlock" and confirmed(c) and cells[c]["M"]["cell"] != "W":
                rule("m_misses", f"{c}: M answers {cells[c]['M']['cell']}")
            if "M" in modes and c in relabelled and cells[c]["M"]["cell"] != "W":
                rule("m_misses", f"{c}, now a deadlock case: M answers {cells[c]['M']['cell']}")
            say(f"{c:<20}" + "  ".join(row))
        say(f"H1: {'every cell as predicted' if not wrong else f'FALSE, {len(wrong)} cells differ'}; "
            "the twelve cells of p2, p7, p14 and p15 were known before and cannot support it")
        for g, members in (("dead", BASE + ["h1"]), ("ctl", list(CONTROLS)), ("pair", PAIRS)):
            got = tuple(sum(cells[c][m]["cell"] == "W" for c in members) for m in modes)
            say(f"total {g}, cases as registered: {got} of {len(members)}, predicted {TOTALS[g][:len(modes)]}")
        for c in CASES + PAIRS:
            e, i = cells[c]["E"]["cell"], cells[c]["I"]["cell"]
            if e != i:
                say(f"E and I differ on {c}: E {e}, I {i}" + ("   <- E warns and I does not" if e == "W" else ""))
        for c in CASES + PAIRS:
            for m in modes:
                if cells[c][m]["cell"] == "D":
                    say(f"only DEFER, {c}, mode {m}: {cells[c][m]['why'][:400]}")
    else:
        say("measurement 1 was not run")

    say("\n== H2, live runs of the cases")
    for kind, label in (("delayed", "delayed"), ("normal", "normal"), ("long", "delayed, pause 0.2 s")):
        for c in CASES:
            if c not in live[kind]:
                continue
            x = live[kind][c]
            say(f"{label:<9} {c:<4} deadlocks {x['hits']} of {x['trials']} (client {x['hits_client']}, counter {x['hits_counter']}); "
                f"overlapped {x['overlapped']}; valid {x['valid']}; states {x['states']}"
                + (f"; UNEXPECTED ERRORS {x['strange']}" if x["strange"] else ""))
            if x["valid"] < (459 if kind == "normal" else 100):
                rule("few459" if kind == "normal" else "few100", f"{c}, {label}: {x['valid']} valid trials"
                     + (f", they exclude {excluded(x['valid'])}%" if kind == "normal" else ""))
            if x["hits"] and c in CONTROLS:
                rule("control", f"{c}, {label}: {x['hits']} deadlocks; first message: {x['details'][0][:600]}")
    for c in BASE:
        mine = [n for n, b in CONTROLS.items() if b == c]
        if c in live["delayed"] and live["delayed"][c]["hits"] < 50:
            again = live["long"].get(c)
            rule("base_low", f"{c}: {live['delayed'][c]['hits']}; its controls are {' '.join(mine)}; with 0.2 s: "
                 + (f"{again['hits']}" + ("" if again["hits"] >= 50 else ", so these controls are \"not tested\"") if again else "not run yet"))
        if c in live["normal"] and not live["normal"][c]["hits"]:
            rule("base_normal", f"{c}; its controls are {' '.join(mine)}")
    for c in live["long"]:
        base = CONTROLS.get(c, c)
        if base not in live["delayed"] or live["delayed"][base]["hits"] >= 50:
            say(f"NOTE: {c} was repeated with 0.2 s, but the amendment allows this only if {base} stays below 50")
    if "h1" in live["delayed"]:
        if complete and not hits["h1"]:
            rule("h1", "0 deadlocks in all trials of h1")
        elif not live["delayed"]["h1"]["hits"]:
            say("NOTE: h1 did not deadlock in the delayed trials, although H2 predicts it")
    if relabelled:
        say(f"NOTE: {' '.join(relabelled)} count as deadlock cases now. dead.total and ctl.total have changed, "
            "so every sentence that says \"five\" or \"six\" must be changed by hand.")

    say("\n== H3, TPC-C")
    if check:
        say(f"3a: the counter rose in {check['hits_counter']} of {check['trials']} trials, the client saw {check['hits_client']} errors 40P01, "
            f"the second client waited in {check['waits']} of 10")
        if not check["works"]:
            rule("3a", "see the line 3a above")
    for k, x in hold.items():
        say(f"3b: {k}: {x['waits']} waits in {x['valid']} valid trials of {x['trials']}; states {x['states']}; "
            f"DELIVERY did not deliver the chosen order in {x['undelivered']} trials")
        if x["valid"] < 100:
            rule("few100", f"hold test {k}: {x['valid']} valid trials")
        if x["waits"]:
            rule("hold", f"{k}: {x['waits']} waits; first message: {x['details'][0][:600]}")
    for p, x in pairs.items():
        who = " ".join(m for m in modes if cells and cells[p][m]["cell"] == "W") or "no mode"
        say(f"3c: {p}: deadlocks {x['hits']} in {x['valid']} valid trials of {x['trials']}; warned by {who}; not valid: {x['short']} by too "
            f"little overlap, {x['unexpected'] - x['short']} by an error {x['strange']}; excluded rate without a deadlock {excluded(x['valid'])}%; "
            f"DELIVERY did not deliver the chosen order in {x['undelivered']} trials")
        other = set(x["strange"]) - ({"23503"} if "NEWORD" in p else set())
        if other:
            say(f"UNEXPECTED ERRORS in {p}: {sorted(other)}")
        if x["valid"] < 459:
            rule("few459", f"{p}: {x['valid']} valid trials exclude {excluded(x['valid'])}%")
        if x["hits"]:
            rule("pair_dead", f"{p}: {x['hits']} deadlocks; warned by {who}; first message: {x['details'][0][:600]}")
        if cells and who == "no mode":
            say(f"NOTE: {p} was run although no mode warned")
    if pairs and not any(x["hits"] for x in pairs.values()):
        rule("pair_none", f"{len(pairs)} pairs were run")
    not_run = [p for p in warned if p not in pairs]
    if not_run:
        say(f"PAIRS WITH A WARNING THAT WERE NOT RUN: {' '.join(not_run)}; the amendment asks for them")

    say("\n== Rows of the decision table that apply (amendment, section 7)")
    if rehearsal:
        say("not applied: a rehearsal shows no result")
    for key in () if rehearsal else RULES:
        facts = [f for k, f in rep.rules if k == key]
        if facts:
            say(f"* {RULES[key][0]}" + (f"\n    -> {RULES[key][1]}" if RULES[key][1] else ""))
            for f in facts:
                say(f"    {f}")
    if not rep.rules and not rehearsal:
        say("none")

    say("\n== Sentences of the paper and the response")
    say("- every \"0 of 500\" needs the number of trials that overlapped next to it (names overlap.<case>)")
    say("- h1 is found by reading COMMIT and not by added locks; do not call it a deadlock that needs an added lock")
    say("- p14 counts as found at table level only")
    say("- if two names print the same number, read the sentence again: it may say more than the numbers do")
    say("\n== Names without a value")
    for n, why in sorted(rep.missing.items()):
        say(f"{n}: {why}")
    if not rep.missing:
        say("none")


def write(rep, out, rehearsal):
    files = {f: os.path.join(out, f) for f in ("numbers.tex", "numbers.json", "check.txt")}
    for f in files.values():
        need(not os.path.exists(f), f"{f} exists; results are never overwritten")
    mark = "R" if rehearsal else ""
    values = {n: (v + mark, s, k) for n, (v, s, k) in rep.values.items()}
    need(not set(values) & set(rep.missing), f"defined and undefined at once: {sorted(set(values) & set(rep.missing))}")
    os.makedirs(out, exist_ok=True)
    with open(files["numbers.tex"], "x", encoding="utf-8") as fh:
        fh.write("% written by make_numbers.py; do not edit\n" + ("% REHEARSAL, no results\n" if rehearsal else ""))
        fh.writelines(f"\\kstdef{{{n}}}{{{v}}}\n" for n, (v, _, _) in values.items())
    with open(files["numbers.json"], "x", encoding="utf-8") as fh:
        json.dump({"rehearsal": rehearsal, "undefined": rep.missing,
                   "numbers": [{"name": n, "value": v, "source": s, "key": k} for n, (v, s, k) in values.items()]},
                  fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    with open(files["check.txt"], "x", encoding="utf-8") as fh:
        fh.write("\n".join(rep.lines) + "\n")
    return len(values)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results")
    ap.add_argument("out")
    ap.add_argument("--commit-date")
    ap.add_argument("--partial", action="store_true")
    ap.add_argument("--rehearsal", action="store_true")
    a = ap.parse_args(argv)
    try:
        rep = collect(a.results, a.partial, a.rehearsal, a.commit_date)
        n = write(rep, a.out, a.rehearsal)
    except (Stop, KeyError, ValueError, OSError, TypeError, AttributeError) as e:
        what = str(e) if isinstance(e, Stop) else f"a file does not have the expected form: {type(e).__name__} {e}"
        sys.exit(f"STOP, nothing was written: {what}")
    applies = sorted({k for k, _ in rep.rules})
    print(f"{n} values, {len(rep.missing)} names without a value; "
          + ("REHEARSAL" if a.rehearsal else f"rows of the decision table that apply: {len(applies)}") + f"; read {os.path.join(a.out, 'check.txt')}")


if __name__ == "__main__":
    main()
