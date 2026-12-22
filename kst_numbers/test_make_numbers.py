#!/usr/bin/env python3
"""Tests of make_numbers.py and, where it is present, of fill_response.py (the letter to the reviewers).

Run in this folder: python3 -B -m unittest test_make_numbers. All result folders are invented here or
come from the rehearsal without overlap. The analyzer runs only on the two toy pairs of
tests/test_modes_kst.py, with the Python that SQLRISK_PYTHON names or else with the one that runs the
tests. No database is used. Tests whose files are not part of this copy are skipped.
"""
import collections
import contextlib
import csv
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_numbers as mn     # noqa: E402
try:
    import fill_response as fr
except ImportError:
    fr = None

ROOT = os.path.dirname(HERE)
PYTHON = os.environ.get("SQLRISK_PYTHON", sys.executable)


def first(*paths):
    """The first of the paths below ROOT that exists: the working folder and the repository differ."""
    return next((p for p in (os.path.join(ROOT, *x.split("/")) for x in paths) if os.path.exists(p)), "")


AMENDMENT = first("design/AMENDMENT_KST_2026-12-20_EN.md", "prereg/AMENDMENT_KST_2026-12-20_EN.md", "PREREGISTRATION_AMENDMENT_2.md")
ORACLE = first("design/oracle_kst.py", "oracle_kst.py")
TOOL = os.path.dirname(first("tool/ablation_kst.py", "ablation_kst.py"))
OLD_FILES = first("tool/evidence/old_files", "prereg/evidence_M_2026-12-20/old_files", "results/kst/m1_old_files")
REHEARSAL = first("rehearsal_1220_0924")
RESPONSE = os.path.join(HERE, "RESPONSE_v2.md")
A, B = ["p2", "p7", "p15", "n1", "n2", "n4", "n5", "h1"], ["p14", "n3", "n6"]


def trial_fields():
    with open(ORACLE) as fh:
        text = fh.read()
    part = text[text.index("FIELDS = ["):]
    return eval(part[9:part.index("]") + 1])       # the list of column names in the runner


FIELDS = trial_fields()


class World:
    """An invented results folder. Every value can be changed before write()."""

    def __init__(self):
        self.cells = {c: dict(v) for c, v in mn.PREDICTED.items()}
        self.delayed = {"p2": 97, "p7": 88, "p14": 91, "p15": 93, "h1": 52}
        self.normal = {"p2": 11, "p7": 4, "p14": 9, "p15": 13, "h1": 3}
        self.overlap = 60                           # normal trials that overlap
        self.long = {}                              # case: hits with the pause of 0.2 s
        self.counter, self.waits = 96, 10
        self.hold = {"NEWORD_DELIVERY": 0, "DELIVERY_NEWORD": 0}
        self.pairs = {"m3c_neword_delivery": ["NEWORD_DELIVERY"],
                      "m3c_other_pairs": ["NEWORD_PAYMENT", "DELIVERY_PAYMENT", "PAYMENT_PAYMENT"]}
        self.pair_hits, self.short = {}, {"NEWORD_DELIVERY": 7}
        self.modes, self.start = "EIM", "2026-12-22T09:%02d:00.000+07:00"
        self.minute, self.seed = 0, mn.SEED
        # knobs added on 21 Dec 2026 for class Mutants; with their defaults the files are the same as before
        self.errors, self.hold_rows, self.undelivered = {}, {}, {}      # (protocol, case): last trials end in 57014; name: (rows, last rows invalid); name: probes False
        self.pair_valid, self.pair_errors, self.pair_undelivered = {}, {}, {}   # pair: valid trials; trials ending in 23503; notes "delivered": false

    def write(self, root):
        self.root = root
        self.ablation("m1_modes" if self.modes == "EIM" else "m1_modes_EI")
        if self.modes == "EIM":
            self.old_files()
        self.cases("m2_delayed_a", "delayed", A, 100, 0.05, self.delayed)
        self.cases("m2_normal_a", "normal", A, 500, 0.0, self.normal)
        self.cases("m2_delayed_b", "delayed", B, 100, 0.05, self.delayed)
        self.cases("m2_normal_b", "normal", B, 500, 0.0, self.normal)
        if self.long:
            self.cases("m2_delayed_long", "delayed", list(self.long), 100, 0.2, self.long)
        self.count()
        self.holding()
        for f, ps in self.pairs.items():
            self.pairing(f, ps)
        return root

    # -- files
    def save(self, folder, summary, rows, params):
        d = os.path.join(self.root, folder)
        os.makedirs(d)
        self.minute += 1
        meta = {"started": self.start % self.minute, "finished": (self.start % self.minute).replace(":00.000", ":30.000"),
                "seed": self.seed, "serial": False, "parameters": params, "server_version": "PostgreSQL 16.9 (Homebrew) on x",
                "connection": {"port": "5441"}, "md5": {"oracle_kst.py": "a"}}
        for name, x in (("run.json", meta), ("summary.json", summary)):
            with open(os.path.join(d, name), "w") as fh:
                json.dump(x, fh)
        with open(os.path.join(d, "trials.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS)
            w.writeheader()
            w.writerows(rows)

    def row(self, case, protocol, n, block, overlap, hit, states, **more):
        seen = "40P01" in states
        return {"case": case, "protocol": protocol, "block": n // block, "trial": n, "first": mn.CALLS[case][0],
                "second": mn.CALLS[case][1], "start0_ms": 1.0, "end0_ms": 10.0, "start1_ms": 10.0 - overlap,
                "end1_ms": 10.0 - overlap + 50, "overlap_ms": round(overlap, 3), "state0": states[0], "state1": states[1],
                "deadlocks_before": 5, "deadlocks_after": 6 if hit else 5, "hit_client": seen, "hit_counter": hit,
                "hit": hit, "valid": True, "message0": '{"detail": "rows"}' if seen else "", **more}

    def total(self, rows, **more):
        states = {}
        for r in rows:
            for k in ("state0", "state1"):
                states[r[k]] = states.get(r[k], 0) + 1
        return {"trials": len(rows), "hits": sum(r["hit"] for r in rows), "hits_client": sum(r["hit_client"] for r in rows),
                "hits_counter": sum(r["hit_counter"] for r in rows), "unexpected": sum(not r["valid"] for r in rows),
                "states": states, **more}

    def case_rows(self, c, protocol, trials, hits, seen=True):
        rng, rows = random.Random(f"{mn.SEED}:{c}:{protocol}"), []
        bad = trials - self.errors.get((protocol, c), 0)          # from this trial on, the trials end in an unexpected error
        for n in range(trials):
            d = {f"delay{k}_ms": round(rng.uniform(0, 0.020) * 1000, 3) for k in "01"}
            meets = protocol != "normal" or n < self.overlap
            states = ("40P01", "ok") if n < hits and seen else ("ok", "23503" if c in mn.EXPECTED_ERROR else "ok")
            if n >= bad:
                states = (states[0], "57014")
            rows.append(self.row(c, protocol, n, 100, 4.0 if meets else -3.0, n < hits, states, **d))
            rows[-1]["valid"] = n < bad
        return rows

    def cases(self, folder, protocol, names, trials, pause, hits):
        summary, rows = [], []
        for c in names:
            mine = self.case_rows(c, protocol, trials, hits.get(c, 0))
            summary.append({"case": c, "protocol": protocol, "pause_s": pause, "one_transaction": c not in ("h1", "n5"),
                            "min_overlap_ms": 0.2, "overlapped": sum(r["overlap_ms"] >= 0.2 for r in mine), **self.total(mine)})
            rows += mine
        self.save(folder, summary, rows, {"cases": names, "protocol": protocol, "trials": trials, "pause": pause})

    def count(self):
        live = self.case_rows("p2", "handler", 100, self.counter, seen=False)
        s = self.total(live, overlapped=100, min_overlap_ms=0.2)
        held = [{"case": "p2", "protocol": "hold", "trial": n, "state0": "ok", "state1": "55P03" if n < self.waits else "ok"} for n in range(10)]
        self.save("m3a_counter", {"handler": s, "hold_waits": self.waits, "counting_method_works": self.counter >= 50 and self.waits == 10},
                  live + held, {"trials": 100, "pause": 0.05, "hold_trials": 10})

    def holding(self):
        summary, rows = [], []
        for name, waits in self.hold.items():
            size, bad = self.hold_rows.get(name, (100, 0))
            gone = self.undelivered.get(name, 0)
            mine = [{"case": name, "protocol": "hold", "trial": n, "state0": "57014" if n >= size - bad else "ok", "state1": "55P03" if n < waits else "ok",
                     "valid": n < size - bad, "message1": '{"context": "while locking tuple (3,7) in relation customer"}' if n < waits else "",
                     "note": json.dumps({"probe": f"probe0={n >= gone}"})} for n in range(size)]
            states = dict(collections.Counter(f"{r['state0']}/{r['state1']}" for r in mine))
            summary.append({"first": name.split("_")[0], "second": name.split("_")[1], "trials": size, "valid": size - bad, "waits": waits, "states": states})
            rows += mine
        self.save("m3b_hold", summary, rows, {"trials_per_direction": 100})

    def pairing(self, folder, names):
        summary, rows = [], []
        for p in names:
            short, hits = self.short.get(p, 0), self.pair_hits.get(p, 0)
            valid, errors, gone = self.pair_valid.get(p, 500), self.pair_errors.get(p, 0), self.pair_undelivered.get(p, 0)
            mine = [self.row(p, "pairs", n, 500, 0.1 if n < short else 1.5, short + errors <= n < short + errors + hits,
                             ("ok", "23503" if short <= n < short + errors else "ok"), note=json.dumps({"delivered": False} if n < gone else {}))
                    for n in range(valid + short + errors)]
            for r in mine[:short + errors]:
                r["valid"] = False
            summary.append({"case": p, "protocol": "pairs", "valid": valid, **self.total(mine)})
            rows += mine
        self.save(folder, summary, rows, {"pairs": ",".join(p.replace("_", "/") for p in names), "trials": 500, "limit": 1500, "min_overlap_ms": 0.2})

    def ablation(self, folder):
        d = os.path.join(self.root, folder)
        os.makedirs(d)
        results, rows = [], []
        for c in mn.CASES + mn.PAIRS:
            for m in self.modes:
                cell, t = self.cells[c][m], {"E": 2.0, "I": 3.0, "M": 5.0}[m] + (4 if c == "n4" else 0)
                x = {"case": c, "kind": mn.KIND[c], "first": mn.CALLS[c][0], "second": mn.CALLS[c][1], "mode": m}
                results.append({**x, "warned": cell == "W", "deferred_only": cell == "D", "time_ms_median": t, "time_ms_all": [t] * 20})
                rows.append({**x, "warned": "yes" if cell == "W" else "no", "deferred_only": "yes" if cell == "D" else "no",
                             "cycles": "a holds x" if cell == "W" else "", "swaps": "", "deferred": "the reason" if cell == "D" else "",
                             "not_read": "", "time_ms_all": ";".join([f"{t:.3f}"] * 20)})
        with open(os.path.join(d, "ablation_kst.json"), "w") as fh:
            json.dump({"started": "2026-12-22T09:00:00+07:00", "finished": "2026-12-22T09:00:20+07:00", "repeats": 20, "results": results}, fh)
        with open(os.path.join(d, "ablation_kst.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    def old_files(self):
        shutil.copytree(OLD_FILES, os.path.join(self.root, "m1_old_files"))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.res, self.out = os.path.join(self.tmp, "results"), os.path.join(self.tmp, "out")

    def run_it(self, *options, world=None, results=None):
        if world:
            world.write(self.res)
        with contextlib.redirect_stdout(io.StringIO()):
            mn.main([results or self.res, self.out, *options])
        with open(os.path.join(self.out, "numbers.json")) as fh:
            js = json.load(fh)
        with open(os.path.join(self.out, "check.txt")) as fh:
            self.check = fh.read()
        return {x["name"]: x["value"] for x in js["numbers"]}, js

    def stops(self, *options, text):
        with self.assertRaises(SystemExit) as e:
            self.run_it(*options)
        self.assertIn("STOP, nothing was written", str(e.exception))
        self.assertIn(text, str(e.exception))
        self.assertFalse(os.path.exists(self.out))

    def edit(self, folder, name, change):
        path = os.path.join(self.res, folder, name)
        if name.endswith(".json"):
            with open(path) as fh:
                x = json.load(fh)
            change(x)
            with open(path, "w") as fh:
                json.dump(x, fh)
        else:
            rows = mn.read_csv(path)
            change(rows)
            with open(path, "w", newline="") as fh:
                w = csv.DictWriter(fh, list(rows[0]))
                w.writeheader()
                w.writerows(rows)

    def applies(self, key):
        return f"* {mn.RULES[key][0]}" in self.check


class Predicted(Base):
    def test_all_predictions_met(self):
        v, js = self.run_it("--commit-date", "2026-12-21T08:10:00+07:00", world=World())
        expected = {"dead.E": "1", "dead.I": "4", "dead.M": "5", "dead.total": "5", "ctl.E": "1", "ctl.I": "5", "ctl.M": "1",
                    "ctl.total": "6", "ctl.dead": "0", "add.dead": "3", "add.ctl": "4", "add.pair": "2", "pair.E": "2", "pair.I": "4", "pair.M": "1", "defer.dead.M": "0",
                    "defer.ctl.M": "0", "defer.pair.M": "0", "cell.p2.E": "W", "cell.p7.E": "--", "cell.NEWORD_DELIVERY.M": "W",
                    "delayed.p2": "97", "normal.p7": "4", "overlap.n1": "60", "normal.n1": "0", "counter.hits": "96",
                    "counter.client": "0", "counter.waits": "10", "hold.ND": "0", "hold.DN": "0", "pairs.run": "4", "pairs.dead": "0",
                    "pairdead.NEWORD_DELIVERY": "0", "pairvalid.NEWORD_DELIVERY": "500", "pairtrials.NEWORD_DELIVERY": "507",
                    "time.E": "2.0", "time.I": "3.0", "time.M": "5.0", "time.max": "9.0", "old.M.same": "176", "old.labels": "176",
                    "pairs.excl": "1", "pairs.notrun": "0", "has.M": "1", "commit.date": "21 December 2026"}
        self.assertEqual({k: v.get(k) for k in expected}, expected)
        self.assertEqual(js["undefined"], {})
        self.assertIn("H1: every cell as predicted", self.check)
        self.assertEqual([k for k in mn.RULES if self.applies(k)], ["pair_none"])
        with open(os.path.join(self.out, "numbers.tex")) as fh:
            self.assertIn("\\kstdef{dead.E}{1}\n", fh.read())
        self.assertTrue(all(x["source"] and x["key"] for x in js["numbers"]))

    def test_never_overwrites(self):
        self.run_it(world=World())
        with self.assertRaises(SystemExit) as e:
            self.run_it()
        self.assertIn("exists", str(e.exception))

    def test_rules_are_the_words_of_the_amendment(self):
        with open(AMENDMENT, encoding="utf-8") as fh:
            text = fh.read()
        for left, right in mn.RULES.values():
            self.assertIn(f"| {left} | {right} |" if right else left, text)

    def test_predictions_are_those_of_the_amendment(self):
        with open(AMENDMENT, encoding="utf-8") as fh:
            part = fh.read().split("**H1, warnings.**")[1].split("H1 is false")[0]
        lines = [[x.strip(" *") for x in l.strip("| ").split("|")] for l in part.split("\n") if l.startswith("|")]
        table = {l[0]: [x.replace("†", "").strip() for x in l[1:]] for l in lines if len(l) == 4}
        named = {"NEWORD/DELIVERY", "NEWORD/PAYMENT, DELIVERY/PAYMENT", "PAYMENT/PAYMENT"}
        seen = 0
        for label, cells in table.items():
            names = [x.replace("/", "_") for x in label.split(", ")]
            if label in named or all(n in mn.CASES for n in names):
                for n in names:
                    seen += 1
                    self.assertEqual(["W" if x == "warning" else "--" for x in cells], [mn.PREDICTED[n][m] for m in "EIM"], n)
        self.assertEqual(seen, 15)


class Different(Base):
    def test_control_with_one_deadlock(self):
        w = World()
        w.normal["n2"] = 1
        v, _ = self.run_it(world=w)
        self.assertEqual([v[k] for k in ("normal.n2", "dead.total", "ctl.total", "ctl.dead")], ["1", "6", "5", "1"])
        self.assertEqual([v[k] for k in ("dead.I", "dead.M", "ctl.I", "ctl.M")], ["5", "5", "4", "1"])
        self.assertTrue(self.applies("control") and self.applies("m_misses"))
        self.assertIn("must be changed by hand", self.check)

    def test_h1_without_a_deadlock(self):
        w = World()
        w.delayed["h1"] = w.normal["h1"] = 0
        v, _ = self.run_it(world=w)
        self.assertEqual([v[k] for k in ("dead.total", "dead.E", "dead.I", "dead.M")], ["4", "1", "4", "4"])
        self.assertTrue(self.applies("h1"))
        self.assertFalse(self.applies("m_misses"))

    def test_refined_version_missing(self):
        w = World()
        w.modes = "EI"
        v, js = self.run_it(world=w)
        self.assertEqual((v["has.M"], v["dead.I"], v["ctl.I"]), ("0", "4", "5"))
        for n in ("dead.M", "ctl.M", "pair.M", "defer.dead.M", "time.M", "cell.n1.M", "old.M.same"):
            self.assertNotIn(n, v)
            self.assertIn(n, js["undefined"])

    def test_both_folders_of_measurement_1(self):
        World().write(self.res)
        shutil.copytree(os.path.join(self.res, "m1_modes"), os.path.join(self.res, "m1_modes_EI"))
        self.stops(text="both m1_modes and m1_modes_EI")

    def test_warned_pair_not_run(self):
        w = World()
        w.cells["NEWORD_NEWORD"]["M"] = "W"
        v, _ = self.run_it(world=w)
        self.assertEqual((v["pairs.warned"], v["pairs.notrun"], v["pairs.run"], v["pair.M"]), ("5", "1", "4", "2"))
        self.assertIn("WERE NOT RUN: NEWORD_NEWORD", self.check)
        self.assertTrue(self.applies("cell"))

    def test_further_pair_folder_is_read(self):
        w = World()
        w.cells["NEWORD_NEWORD"]["M"], w.pairs["m3c_more"] = "W", ["NEWORD_NEWORD"]
        v, _ = self.run_it(world=w)
        self.assertEqual((v["pairs.run"], v["pairvalid.NEWORD_NEWORD"], v["pairs.notrun"]), ("5", "500", "0"))

    def test_pair_run_twice(self):
        w = World()
        w.pairs["m3c_again"] = ["NEWORD_DELIVERY"]
        w.write(self.res)
        self.stops(text="run twice")

    def test_pair_with_a_deadlock_that_only_the_counter_sees(self):
        w = World()
        w.pair_hits["NEWORD_DELIVERY"] = 2
        v, _ = self.run_it(world=w)
        self.assertEqual((v["pairdead.NEWORD_DELIVERY"], v["pairs.dead"]), ("2", "1"))
        self.assertTrue(self.applies("pair_dead"))
        self.assertFalse(self.applies("pair_none"))

    def test_failed_counter_gives_no_number_of_deadlocks(self):
        w = World()
        w.counter = 49
        v, js = self.run_it(world=w)
        self.assertTrue(self.applies("3a"))
        self.assertIn("pairvalid.NEWORD_DELIVERY", v)
        self.assertNotIn("pairs.dead", v)
        self.assertIn("pairdead.NEWORD_DELIVERY", js["undefined"])

    def test_wait_in_the_hold_test(self):
        w = World()
        w.hold["DELIVERY_NEWORD"] = 3
        v, _ = self.run_it(world=w)
        self.assertEqual((v["hold.ND"], v["hold.DN"]), ("0", "3"))
        self.assertTrue(self.applies("hold"))
        self.assertIn("tuple (3,7) in relation customer", self.check)

    def test_other_answers(self):
        w = World()
        w.cells["n1"]["M"], w.cells["h1"]["E"], w.cells["h1"]["M"], w.cells["n2"]["M"] = "W", "W", "D", "D"
        v, _ = self.run_it(world=w)
        self.assertEqual((v["dead.E"], v["dead.M"], v["ctl.M"], v["defer.dead.M"], v["defer.ctl.M"]), ("2", "4", "2", "1", "1"))
        self.assertTrue(all(self.applies(k) for k in ("more", "e_finds", "m_misses", "cell")))
        self.assertIn("H1: FALSE, 3 cells differ", self.check)       # DEFER on n2 was not predicted and is no difference
        self.assertIn("E warns and I does not", self.check)

    def test_low_base_case_and_longer_pause(self):
        w = World()
        w.delayed["p15"], w.normal["p15"], w.long = 30, 0, {"p15": 80, "n4": 0}
        v, _ = self.run_it(world=w)
        self.assertEqual((v["delayed.p15"], v["delayed02.p15"], v["delayed02.n4"]), ("30", "80", "0"))
        self.assertTrue(self.applies("base_low") and self.applies("base_normal"))


class Stops(Base):
    def setUp(self):
        super().setUp()
        World().write(self.res)

    def test_summary_and_trials_differ(self):
        self.edit("m2_normal_a", "summary.json", lambda x: x[0].update(hits=12))
        self.stops(text="the two calculations differ, 12 and 11")

    def test_every_summary_number_is_compared(self):
        for folder, key in (("m2_normal_b", "overlapped"), ("m2_delayed_a", "hits_counter"), ("m2_delayed_a", "unexpected"),
                            ("m3b_hold", "waits"), ("m3b_hold", "valid"), ("m3c_other_pairs", "valid"), ("m3c_neword_delivery", "trials")):
            with self.subTest(folder=folder, key=key):
                self.edit(folder, "summary.json", lambda x: x[0].update({key: x[0][key] + 1}))
                self.stops(text="the two calculations differ")
                self.edit(folder, "summary.json", lambda x: x[0].update({key: x[0][key] - 1}))
        self.edit("m3a_counter", "summary.json", lambda x: x.update(hold_waits=9))
        self.stops(text="the two calculations differ")

    def test_changed_trial(self):
        for name, value, text in (("hit", "True", "the two calculations differ"), ("state1", "57014", "the two calculations differ"),
                                  ("overlap_ms", "0.3", "does not follow from the times"), ("delay0_ms", "1.0", "from the seed"),
                                  ("trial", "7", "trial numbers"), ("second", "n1a_place_order", "other procedures")):
            with self.subTest(column=name):
                keep = {}

                def change(rows):
                    keep["old"] = rows[-1][name]
                    rows[-1][name] = value
                self.edit("m2_normal_b", "trials.csv", change)
                self.stops(text=text)
                self.edit("m2_normal_b", "trials.csv", lambda rows: rows[-1].update({name: keep["old"]}))

    def test_folder_missing(self):
        shutil.rmtree(os.path.join(self.res, "m3b_hold"))
        self.stops(text="missing folders: ['m3b_hold']")
        v, js = self.run_it("--partial")
        self.assertNotIn("hold.ND", v)
        self.assertIn("hold.ND", js["undefined"])
        self.assertIn("hold.ND: m3b_hold was not run", self.check)

    def test_run_that_did_not_end(self):
        os.remove(os.path.join(self.res, "m3b_hold", "summary.json"))
        self.stops(text="did not end")
        self.stops("--partial", text="did not end")

    def test_other_protocol(self):
        changes = [(lambda x: x.update(seed=1), "seed 1"), (lambda x: x.update(serial=True), "rehearsal and no result"),
                   (lambda x: x["parameters"].update(trials=99), "99 trials"), (lambda x: x["parameters"].update(pause=0.1), "pause 0.1"),
                   (lambda x: x["connection"].update(port="5440"), "port 5440"), (lambda x: x.update(server_version="PostgreSQL 17.0 "), "17.0"),
                   (lambda x: x["parameters"].update(protocol="normal"), "protocol normal")]
        path = os.path.join(self.res, "m2_delayed_b", "run.json")
        with open(path) as fh:
            good = fh.read()
        for change, text in changes:
            with self.subTest(text=text):
                self.edit("m2_delayed_b", "run.json", change)
                self.stops(text=text)
                with open(path, "w") as fh:
                    fh.write(good)

    def test_case_missing_or_twice(self):
        self.edit("m1_modes", "ablation_kst.csv", lambda rows: rows.append(rows[0]))
        self.stops(text="more than once [('p2', 'E')]")
        self.edit("m1_modes", "ablation_kst.csv", lambda rows: rows.__delitem__(slice(-2, None)))
        self.stops(text="missing [('SLEV_SLEV', 'M')]")

    def test_case_run_in_two_folders(self):
        shutil.copytree(os.path.join(self.res, "m2_normal_b"), os.path.join(self.res, "x"))
        shutil.rmtree(os.path.join(self.res, "m2_normal_a"))
        os.rename(os.path.join(self.res, "x"), os.path.join(self.res, "m2_normal_a"))
        self.stops(text="appear in two folders")

    def test_answer_without_a_cycle(self):
        self.edit("m1_modes", "ablation_kst.csv", lambda rows: rows[0].update(cycles=""))
        self.stops(text="p2 mode E, answer: the two calculations differ")

    def test_changed_label_of_an_old_file(self):
        def change(rows):
            rows[0]["outcome"] = "FN"
        self.edit("m1_old_files", "detections_M.csv", change)
        self.stops(text="labels with the same outcome: the two calculations differ, (175, 176) and (176, 176)")
        path = os.path.join(self.res, "m1_old_files", "compare.txt")
        with open(path) as fh:
            text = fh.read()
        new = "    p1_x: TP [a] extra [] -> TP [a] extra [b]  (4 labels)\n    p1_x: TP [a] extra [] -> FN [] extra []  (1 labels)\n"
        head = text.index("mode M")
        at = text.index("\n", head) + 1
        with open(path, "w") as fh:
            fh.write(text[:at] + new + text[at:])
        v, _ = self.run_it()
        self.assertEqual((v["old.M.same"], v["old.labels"]), ("175", "176"))

    def test_time_differs(self):
        self.edit("m1_modes", "ablation_kst.json", lambda x: x["results"][0].update(time_ms_median=2.5))
        self.stops(text="medians of the time differ")

    def test_commit_after_the_first_run(self):
        self.stops("--commit-date", "2026-12-22T09:01:00+07:00", text="started before the commit")


class Real(Base):
    """The formats that the two programs really write."""

    @unittest.skipUnless(REHEARSAL, "no rehearsal in this copy")
    def test_rehearsal_is_refused(self):
        with self.assertRaises(SystemExit) as e:
            self.run_it("--partial", results=REHEARSAL)
        self.assertIn("this is a rehearsal and no result", str(e.exception))

    @unittest.skipUnless(REHEARSAL, "no rehearsal in this copy")
    def test_rehearsal_marks_every_value(self):
        v, js = self.run_it("--partial", "--rehearsal", results=REHEARSAL)
        self.assertTrue(js["rehearsal"] and all(x.endswith("R") for x in v.values()))
        self.assertEqual((v["normal.n1"], v["overlap.n1"], v["pairvalid.NEWORD_DELIVERY"], v["holdvalid.ND"]), ("0R", "0R", "60R", "45R"))
        self.assertIn("nothing in this file is a result", self.check)
        self.assertNotIn("* ", self.check)

    def test_toy_cases_of_the_analyzer(self):
        code = ("import sys, pathlib; sys.path[:0] = [sys.argv[1], sys.argv[1] + '/tests']; "
                "from test_modes_kst import _manifest; print(_manifest(pathlib.Path(sys.argv[2])))")
        tool, env = TOOL, {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        m = subprocess.run([PYTHON, "-B", "-c", code, tool, self.tmp], capture_output=True, text=True, env=env, check=True).stdout.strip()
        out = os.path.join(self.tmp, "toy_out")
        subprocess.run([PYTHON, "-B", os.path.join(tool, "ablation_kst.py"), m, out], capture_output=True, text=True, env=env, check=True)
        toys = {"toy1": ("tpcc", "take", "drop_member"), "toy2": ("control", "take", "take")}
        cells, _ = mn.read_modes(out, "EIM", toys)
        self.assertEqual({c: "".join(cells[c][m]["cell"][0] for m in "EIM") for c in toys}, {"toy1": "-WW", "toy2": "---"})
        self.assertGreater(cells["toy1"]["M"]["time"], 0)
        with self.assertRaises(mn.Stop):
            mn.read_modes(out, "EIM")


@unittest.skipUnless(fr, "the letter to the reviewers is not part of this copy")
class Fill(Base):
    NUMBERS = {"a.b": "3", "c": "0", "cell.x.E": "--"}

    def test_values_and_choice(self):
        text = "We saw {{a.b}} of 5.\n%IF c = 0 | None, {{cell.x.E}}.\n%IF c > 0 | Some.\nEnd.\n"
        self.assertEqual(fr.fill(text, self.NUMBERS), "We saw 3 of 5.\nNone, \u2013.\nEnd.\n")

    def test_choice_inside_a_paragraph_and_two_conditions(self):
        text = "%IF a.b >= 3 and c = 0 | One.\n%IF a.b < 3 or c > 0 | Two.\n"
        self.assertEqual(fr.fill(text, self.NUMBERS), "One.\n")

    def test_single_lines_words_and_names(self):
        text = "%IF? c > 0 | No.\n%IF? a.b = a.b and cell.x.E != W | Yes.\n%IF c = 0 or missing = 1 | Read from left to right.\n"
        self.assertEqual(fr.fill(text, self.NUMBERS), "Yes.\nRead from left to right.\n")

    def test_stops(self):
        for text, part in (("{{x}}", "x"), ("%IF y = 0 | a\n", "y"), ("%IF c > 0 | a\n%IF c > 1 | b\n", "0 of the lines"),
                           ("%IF c = 0 | a\n%IF a.b = 3 | b\n", "2 of the lines"), ("%IF c is 0 | a\n", "cannot read"), ("a {{b c}}", "left")):
            with self.subTest(text=text), self.assertRaises(SystemExit) as e:
                fr.fill(text, self.NUMBERS)
            self.assertIn(part, str(e.exception))

    def outcomes(self):
        w = World()
        yield "all as predicted", w
        w = World()
        w.modes = "EI"
        yield "no refined version", w
        w = World()
        w.normal["n2"] = 1
        yield "a control deadlocks", w
        w = World()
        w.delayed["h1"] = w.normal["h1"] = 0
        yield "h1 does not deadlock", w
        w = World()
        w.pair_hits["NEWORD_DELIVERY"] = 2
        yield "a pair deadlocks", w
        w = World()
        w.hold["NEWORD_DELIVERY"] = 3
        yield "a wait", w
        w = World()
        w.normal["p7"] = 0
        yield "base case without a normal deadlock", w
        w = World()
        w.counter = 10
        yield "counter fails", w

    def test_response_fills_for_every_outcome(self):
        with open(RESPONSE, encoding="utf-8") as fh:
            text = fh.read()
        for k, (name, w) in enumerate(self.outcomes()):
            with self.subTest(name):
                self.res, self.out = os.path.join(self.tmp, f"r{k}"), os.path.join(self.tmp, f"o{k}")
                v, _ = self.run_it("--commit-date", "2026-12-21T08:10:00+07:00", world=w)
                done = fr.fill(text, {**v, **{f"page.{s}": "p. 1" for s in fr.SECTIONS}})
                self.assertNotRegex(done, r"\{\{|\}\}|%IF|\[n\]")


class Helpers(unittest.TestCase):
    """Added on 21 Dec 2026 after the mutation check of make_numbers.py; the values were worked out by hand."""

    def test_milliseconds(self):
        self.assertEqual([mn.ms(x) for x in (0.234, 1.0, 1.5, 12.34)], ["0.23", "1.0", "1.5", "12.3"])

    def test_milliseconds_rounded_up(self):
        self.assertEqual([mn.ms_up(x) for x in (0.231, 0.24, 1.0, 1.234, 2.31, 3.1)], ["0.24", "0.24", "1.0", "1.3", "2.4", "3.1"])

    def test_excluded_rate(self):
        # 1 - 0.01^(1/n) in percent: n = 50 gives 8.7989, 100 gives 4.5007, 458 gives 1.00046, 459 gives 0.99829, 500 gives 0.9168
        self.assertEqual([mn.excluded(n) for n in (50, 100, 458, 459, 500, 0)], [8.8, 4.6, 1.1, 1.0, 1.0, 100.0])

    def test_a_name_has_one_value_or_one_reason(self):
        rep = mn.Report()
        rep.put("a", 1, "s", "k")
        with self.assertRaisesRegex(mn.Stop, "the name a is given twice"):
            rep.put("a", 2, "s", "k")
        rep.leave(["a"], "why")
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(mn.Stop, r"defined and undefined at once: \['a'\]"):
            mn.write(rep, os.path.join(d, "out"), False)


class Mutants(Base):
    """Added on 21 Dec 2026 after the mutation check of make_numbers.py (608 mutants; 200 survived the tests above).
    Each test kills mutants that no other test killed. Every expected value was worked out by hand."""

    COMMIT = ("--commit-date", "2026-12-21T08:10:00+07:00")

    def fresh(self, k):
        self.res, self.out = os.path.join(self.tmp, f"r{k}"), os.path.join(self.tmp, f"o{k}")

    def test_check_sheet_of_the_predicted_world(self):
        v, js = self.run_it(*self.COMMIT, world=World())
        for line in ("folders read: m1_modes, m1_old_files, m2_delayed_a, m2_delayed_b, m2_normal_a, m2_normal_b, m3a_counter, m3b_hold, "
                     "m3c_neword_delivery, m3c_other_pairs\n",
                     "code and cases with the same md5 in all live runs: yes\n",
                     "total dead, cases as registered: (1, 4, 5) of 5, predicted (1, 4, 5)\n",
                     "total ctl, cases as registered: (1, 5, 1) of 6, predicted (1, 5, 1)\n",
                     "total pair, cases as registered: (2, 4, 1) of 15, predicted (2, 4, 1)\n",
                     "E and I differ on p7: E --, I W\n",
                     "3b: ND: 0 waits in 100 valid trials of 100; states {'ok/ok': 100}; DELIVERY did not deliver the chosen order in 0 trials\n",
                     "3c: NEWORD_DELIVERY: deadlocks 0 in 500 valid trials of 507; warned by E I M; not valid: 7 by too little overlap, "
                     "0 by an error {}; excluded rate without a deadlock 1.0%; DELIVERY did not deliver the chosen order in 0 trials\n",
                     "    4 pairs were run\n\n== Sentences of the paper",      # no line "none" after the rows that apply
                     "== Names without a value\nnone"):
            self.assertIn(line, self.check)
        for text in ("started before measurement 1", "<- E warns", "\nonly DEFER, ", "UNEXPECTED", "NOTE: h1", "was repeated with 0.2 s",
                     "was run although no mode warned", "(amendment, section 7)\nnone"):
            self.assertNotIn(text, self.check)
        keys = {x["name"]: x["key"] for x in js["numbers"]}
        self.assertEqual([keys[n] for n in ("ctl.dead", "add.dead", "dead.M", "defer.dead.M", "pairs.notrun")],
                         ["controls with a deadlock: none", "warned in I and not in E: p7 p14 p15", "warned: p2 p7 p14 p15 h1",
                          "deferred_only: none", "warned and not run: none"])

    def test_facts_name_each_cell_and_each_rule(self):
        w = World()
        w.cells["n1"]["M"], w.cells["h1"]["E"], w.cells["h1"]["I"], w.cells["h1"]["M"], w.cells["n2"]["M"] = "W", "W", "W", "D", "D"
        self.run_it(world=w)
        facts = ("n1, mode M: W, predicted --", "h1, mode E: W, predicted --", "h1, mode I: W, predicted --", "h1, mode M: D, predicted W",
                 "n2, mode M: D, predicted --")
        # under cell and more; under cell and e_finds; under cell only; under cell only; a DEFER of M is no difference
        self.assertEqual([self.check.count(f"    {f}\n") for f in facts], [2, 2, 1, 1, 0])
        self.assertIn("H1: FALSE, 4 cells differ", self.check)
        self.assertIn(f"* {mn.RULES['cell'][0]}\n    h1, mode E", self.check)        # a rule without an action has no line "->"
        self.assertIn("    h1: M answers D\n", self.check)
        self.assertIn("only DEFER, n2, mode M: the reason\n", self.check)
        self.assertIn("only DEFER, h1, mode M: the reason\n", self.check)
        self.assertEqual(self.check.count("\nonly DEFER, "), 2)     # the header and rule m_misses also say "only DEFER"

    def test_rule_lines_show_the_action_and_the_first_message(self):
        w = World()
        w.normal["n2"] = 1
        self.run_it(world=w)
        self.assertIn(f"* {mn.RULES['control'][0]}\n    -> {mn.RULES['control'][1]}\n    n2, normal: 1 deadlocks; first message: "
                      '{"detail": "rows"}\n', self.check)

    def test_single_deadlock_in_a_pair_and_single_wait(self):
        w = World()
        w.pair_hits["NEWORD_PAYMENT"], w.hold["DELIVERY_NEWORD"] = 1, 1
        v, _ = self.run_it(world=w)
        self.assertEqual((v["pairdead.NEWORD_PAYMENT"], v["pairs.dead"], v["hold.DN"], v["pairs.excl"]), ("1", "1", "1", "1"))
        self.assertIn("    NEWORD_PAYMENT: 1 deadlocks; warned by I; first message: error caught in the procedure, see the server log\n", self.check)
        self.assertIn('    DN: 1 waits; first message: {"context": "while locking tuple (3,7) in relation customer"}\n', self.check)

    def test_overlap_of_exactly_the_smallest_overlap_counts(self):
        World().write(self.res)

        def change(rows):
            for r in rows:
                if r["case"] == "DELIVERY_PAYMENT":
                    r.update(start1_ms="9.8", end1_ms="59.8", overlap_ms="0.2")
        self.edit("m3c_other_pairs", "trials.csv", change)
        v, _ = self.run_it()
        self.assertEqual(v["pairvalid.DELIVERY_PAYMENT"], "500")

    def test_counter_with_exactly_fifty_hits(self):
        w = World()
        w.counter = 50
        v, _ = self.run_it(world=w)
        self.assertEqual((v["counter.ok"], v["counter.hits"]), ("1", "50"))
        self.assertFalse(self.applies("3a"))

    def test_live_runs_at_the_thresholds(self):
        for k, (key, bad, rule, fact) in enumerate(((("normal", "n1"), 41, "few459", None),
                                                    (("normal", "n1"), 42, "few459", "    n1, normal: 458 valid trials, they exclude 1.1%\n"),
                                                    (("delayed", "p2"), 1, "few100", "    p2, delayed: 99 valid trials\n"))):
            with self.subTest(key=key, bad=bad):
                self.fresh(k)
                w = World()
                w.errors[key] = bad
                self.run_it(world=w)
                self.assertEqual(self.applies(rule), fact is not None)
                if fact:
                    self.assertIn(fact, self.check)
                self.assertFalse(self.applies("few100" if rule == "few459" else "few459"))

    def test_pairs_at_the_thresholds(self):
        for k, (valid, short, excl) in enumerate(((459, 1041, "1"), (458, 1042, "1.1"))):
            with self.subTest(valid=valid):
                self.fresh(k)
                w = World()
                w.pair_valid["PAYMENT_PAYMENT"], w.short["PAYMENT_PAYMENT"] = valid, short
                v, _ = self.run_it(world=w)
                self.assertEqual((v["pairvalid.PAYMENT_PAYMENT"], v["pairtrials.PAYMENT_PAYMENT"], v["pairs.validmin"], v["pairs.excl"]),
                                 (str(valid), "1500", str(valid), excl))
                self.assertEqual(self.applies("few459"), valid == 458)
                if valid == 458:
                    self.assertIn("    PAYMENT_PAYMENT: 458 valid trials exclude 1.1%\n", self.check)
        self.fresh(2)
        w = World()
        w.pair_valid["PAYMENT_PAYMENT"], w.short["PAYMENT_PAYMENT"] = 499, 101
        w.write(self.res)
        self.stops(text="PAYMENT_PAYMENT: stopped before the registered number of trials")

    def test_hold_test_at_the_thresholds(self):
        for k, (size, bad, valid) in enumerate(((150, 51, "99"), (101, 1, "100"))):
            with self.subTest(size=size):
                self.fresh(k)
                w = World()
                w.hold_rows["DELIVERY_NEWORD"] = (size, bad)
                v, _ = self.run_it(world=w)
                self.assertEqual(v["holdvalid.DN"], valid)
                self.assertEqual(self.applies("few100"), valid == "99")
                if valid == "99":
                    self.assertIn("    hold test DN: 99 valid trials\n", self.check)
        self.fresh(2)
        w = World()
        w.hold_rows["DELIVERY_NEWORD"] = (100, 1)
        w.write(self.res)
        self.stops(text="DELIVERY_NEWORD: stopped before the registered number of trials")

    def test_base_case_at_the_thresholds(self):
        for k, (delayed, long, applies, fact, note) in enumerate((
                (49, {"p15": 49}, True, '    p15: 49; its controls are n4; with 0.2 s: 49, so these controls are "not tested"\n', False),
                (49, {"p15": 50}, True, "    p15: 49; its controls are n4; with 0.2 s: 50\n", False),
                (50, {"n4": 0}, False, None, True))):
            with self.subTest(delayed=delayed, long=long):
                self.fresh(k)
                w = World()
                w.delayed["p15"], w.long = delayed, long
                self.run_it(world=w)
                self.assertEqual(self.applies("base_low"), applies)
                if fact:
                    self.assertIn(fact, self.check)
                self.assertEqual("NOTE: n4 was repeated with 0.2 s, but the amendment allows this only if p15 stays below 50" in self.check, note)
                self.assertEqual(self.check.count("was repeated with 0.2 s"), int(note))

    def test_h1_deadlocks_only_in_normal_trials(self):
        w = World()
        w.delayed["h1"] = 0
        v, _ = self.run_it(world=w)
        self.assertIn("NOTE: h1 did not deadlock in the delayed trials, although H2 predicts it", self.check)
        self.assertFalse(self.applies("h1"))
        self.assertEqual(v["dead.total"], "5")

    def test_h1_without_a_deadlock_is_no_miss_of_m(self):
        w = World()
        w.delayed["h1"] = w.normal["h1"] = 0
        w.cells["h1"]["M"] = "--"
        self.run_it(world=w)
        self.assertTrue(self.applies("h1"))
        self.assertFalse(self.applies("m_misses"))

    def test_orders_that_delivery_did_not_deliver(self):
        w = World()
        w.undelivered["NEWORD_DELIVERY"], w.pair_undelivered["NEWORD_DELIVERY"] = 2, 3
        self.run_it(world=w)
        self.assertIn("3b: ND: 0 waits in 100 valid trials of 100; states {'ok/ok': 100}; DELIVERY did not deliver the chosen order in 2 trials\n",
                      self.check)
        self.assertIn("3c: NEWORD_DELIVERY: deadlocks 0 in 500 valid trials of 507; warned by E I M; not valid: 7 by too little overlap, "
                      "0 by an error {}; excluded rate without a deadlock 1.0%; DELIVERY did not deliver the chosen order in 3 trials\n", self.check)

    def test_errors_in_pairs(self):
        w = World()
        w.pair_errors["NEWORD_PAYMENT"], w.pair_errors["PAYMENT_PAYMENT"] = 2, 1
        v, _ = self.run_it(world=w)
        self.assertEqual((v["pairvalid.NEWORD_PAYMENT"], v["pairtrials.NEWORD_PAYMENT"]), ("500", "502"))
        self.assertIn("3c: NEWORD_PAYMENT: deadlocks 0 in 500 valid trials of 502; warned by I; not valid: 0 by too little overlap, "
                      "2 by an error {'23503': 2}; ", self.check)
        self.assertNotIn("UNEXPECTED ERRORS in NEWORD_PAYMENT", self.check)          # TPC-C asks for an unused item in NEWORD
        self.assertIn("UNEXPECTED ERRORS in PAYMENT_PAYMENT: ['23503']\n", self.check)

    def test_pair_run_without_a_warning(self):
        w = World()
        w.pairs["m3c_more"] = ["NEWORD_NEWORD"]
        self.run_it(world=w)
        self.assertIn("3c: NEWORD_NEWORD: deadlocks 0 in 500 valid trials of 500; warned by no mode; ", self.check)
        self.assertIn("NOTE: NEWORD_NEWORD was run although no mode warned\n", self.check)
        self.assertEqual(self.check.count("was run although no mode warned"), 1)

    def test_runs_with_other_code_or_before_measurement_1_ended(self):
        World().write(self.res)
        self.edit("m2_normal_b", "run.json", lambda x: x.update(md5={"oracle_kst.py": "b"}))
        self.edit("m1_modes", "ablation_kst.json", lambda x: x.update(finished="2026-12-22T09:08:00.000+07:00"))
        self.run_it()
        self.assertIn("code and cases with the same md5 in all live runs: NO, different: oracle_kst.py\n", self.check)
        self.assertIn("NOTE: m3c_neword_delivery started before measurement 1 had ended", self.check)
        self.assertNotIn("NOTE: m3c_other_pairs started", self.check)                # it started when measurement 1 ended

    def test_case_missing_from_a_folder(self):
        World().write(self.res)
        self.edit("m2_normal_b", "summary.json", lambda x: x.pop(next(i for i, s in enumerate(x) if s["case"] == "n6")))
        self.edit("m2_normal_b", "run.json", lambda x: x["parameters"]["cases"].remove("n6"))
        self.edit("m2_normal_b", "trials.csv", lambda rows: rows.__setitem__(slice(None), [r for r in rows if r["case"] != "n6"]))
        self.stops(text="normal trials: cases ['n6'] are missing")
        v, js = self.run_it("--partial")
        self.assertEqual({n: js["undefined"].get(n) for n in ("normal.n6", "overlap.n6", "dead.E", "add.ctl")},
                         {"normal.n6": "the case was not run", "overlap.n6": "the case was not run",
                          "dead.E": "not all cases were run or analysed", "add.ctl": "not all cases were run or analysed"})
        self.assertEqual(v["delayed.n6"], "0")

    def test_reason_when_m_is_not_reported(self):
        w = World()
        w.modes = "EI"
        _, js = self.run_it(world=w)
        self.assertEqual((js["undefined"]["dead.M"], js["undefined"]["defer.ctl.M"]), ("M is not reported", "M is not reported"))

    def test_load_of_tpcc(self):
        World().write(self.res)
        os.makedirs(os.path.join(self.res, "m3_load"))
        path = os.path.join(self.res, "m3_load", "summary.json")
        for x in ({"complete": False, "foreign_keys": 10}, {"complete": True, "foreign_keys": 9}):
            with self.subTest(x=x):
                with open(path, "w") as fh:
                    json.dump(x, fh)
                self.stops(text="m3_load: the TPC-C data are not complete")
        with open(path, "w") as fh:
            json.dump({"complete": True, "foreign_keys": 10}, fh)
        self.run_it()
        self.assertIn("m3_load: ten foreign keys, data complete\n", self.check)
        self.assertNotIn("NOTE: m3_load", self.check)

    def test_commit_date(self):
        World().write(self.res)
        self.stops("--commit-date", "2026-12-21T08:10:00", text="no time zone")
        self.stops("--commit-date", "2026-12-22T09:00:00+07:00", text="started before the commit")    # the moment measurement 1 began
        v, _ = self.run_it("--commit-date", "2026-12-22T08:59:59+07:00")
        self.assertEqual(v["commit.date"], "22 December 2026")

    def test_output_folder(self):
        World().write(self.res)
        os.makedirs(self.out)
        self.run_it()                                       # an empty folder that exists is used
        out = os.path.join(self.tmp, "out2")
        os.makedirs(out)
        open(os.path.join(out, "check.txt"), "w").close()
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            mn.main([self.res, out])
        self.assertIn("check.txt exists; results are never overwritten", str(e.exception))
        self.assertEqual(os.listdir(out), ["check.txt"])    # nothing was written

    def test_no_rule_applies(self):
        World().write(self.res)
        for f in ("m3c_neword_delivery", "m3c_other_pairs"):
            shutil.rmtree(os.path.join(self.res, f))
        self.run_it("--partial")
        self.assertIn("(amendment, section 7)\nnone\n", self.check)

    def test_results_without_measurement_1(self):
        # lines 413 and 416; before this test only the rehearsal, which has no folders of measurement 1, reached them
        World().write(self.res)
        for f in ("m1_modes", "m1_old_files"):
            shutil.rmtree(os.path.join(self.res, f))
        v, js = self.run_it("--partial")
        names = ("has.M", "time.max", "cell.p2.E", "cell.SLEV_SLEV.M", "old.M.same", "old.labels")
        self.assertEqual([js["undefined"].get(n) for n in names], ["m1_modes was not run"] * 4 + ["m1_old_files was not run"] * 2)
        self.assertEqual(v["delayed.p2"], "97")


class MoreStops(Base):
    """Added on 21 Dec 2026 with class Mutants: each guard of make_numbers.py whose removal no earlier test noticed."""

    def setUp(self):
        super().setUp()
        World().write(self.res)
        self.good = os.path.join(self.tmp, "good")
        shutil.copytree(self.res, self.good)

    def fresh(self):
        shutil.rmtree(self.res)
        shutil.copytree(self.good, self.res)

    @staticmethod
    def swap(x):
        x[0], x[1] = x[1], x[0]

    def test_guards(self):
        cases = [
            ("m2_delayed_a", "trials.csv", lambda rows: rows[0].update(valid="yes"), "'yes' is neither True nor False"),
            ("m2_delayed_a", "trials.csv", lambda rows: rows[1].update(valid="False"), "p2, trial 1, valid: the two calculations differ"),
            ("m2_delayed_a", "trials.csv", lambda rows: rows.append(rows.pop(99)), "m2_delayed_a: p2 appears twice"),
            ("m2_delayed_a", "summary.json", lambda x: x.append(x[0]), "a case appears twice in summary.json"),
            ("m2_delayed_a", "summary.json", self.swap, "m2_delayed_a, cases: the two calculations differ"),
            ("m2_delayed_a", "run.json", lambda x: x["parameters"]["cases"].reverse(), "cases asked for: the two calculations differ"),
            ("m2_delayed_a", "summary.json", lambda x: x[0].update(pause_s=0.1), "p2: other protocol, pause or smallest overlap"),
            ("m2_delayed_a", "summary.json", lambda x: x[0].update(one_transaction=False), "p2: the outer transaction is not as in the amendment"),
            ("m1_modes", "ablation_kst.json", lambda x: x.update(repeats=19), "19 repetitions, the amendment says 20"),
            ("m1_modes", "ablation_kst.csv", lambda rows: rows[0].update(kind="tpcc"), "p2 mode E: other kind or procedures"),
            ("m1_modes", "ablation_kst.csv", lambda rows: rows[0].update(warned="no"),
             "p2 mode E, columns warned and deferred_only: the two calculations differ"),
            ("m1_modes", "ablation_kst.csv", lambda rows: rows[0].update(time_ms_all=";".join(["2.000"] * 19)), "p2 mode E: not 20 times"),
            ("m1_old_files", "detections_M.csv", lambda rows: rows[0].update(proc="x"), "labels of I and M differ"),
            ("m3b_hold", "run.json", lambda x: x.update(finished=""), "m3b_hold: the run did not end"),
            ("m3a_counter", "run.json", lambda x: x["parameters"].update(hold_trials=9), "m3a_counter: other trial numbers"),
            ("m3a_counter", "trials.csv", lambda rows: rows[-1].update(case="p7"), "m3a_counter: other rows in trials.csv"),
            ("m3a_counter", "trials.csv", lambda rows: rows[-1].update(trial="11"), "m3a_counter: not ten hold trials"),
            ("m3a_counter", "summary.json", lambda x: x.update(counting_method_works=False), "m3a_counter, verdict: the two calculations differ"),
            ("m3b_hold", "run.json", lambda x: x["parameters"].update(trials_per_direction=99), "99 trials per direction, the amendment says 100"),
            ("m3b_hold", "summary.json", self.swap, "m3b_hold: the two directions are not complete"),
            ("m3b_hold", "trials.csv", lambda rows: rows.sort(key=lambda r: r["case"] == "NEWORD_DELIVERY"),
             "m3b_hold, directions: the two calculations differ"),
            ("m3b_hold", "trials.csv", lambda rows: rows[5].update(trial="7"), "NEWORD_DELIVERY: the trial numbers are not 0, 1, 2"),
            ("m3b_hold", "trials.csv", lambda rows: rows[5].update(valid="False"), "NEWORD_DELIVERY, trial 5, valid: the two calculations differ"),
            ("m3c_other_pairs", "run.json", lambda x: x["parameters"].update(limit=1499), "m3c_other_pairs: other trial numbers"),
            ("m3c_other_pairs", "summary.json", self.swap, "m3c_other_pairs, pairs: the two calculations differ"),
            ("m3c_other_pairs", "run.json", lambda x: x["parameters"].update(pairs="DELIVERY/PAYMENT,NEWORD/PAYMENT,PAYMENT/PAYMENT"),
             "pairs asked for: the two calculations differ"),
            ("m3c_other_pairs", "trials.csv", lambda rows: rows[0].update(protocol="normal"), "unknown pair or protocol, NEWORD_PAYMENT"),
        ]
        for folder, name, change, text in cases:
            with self.subTest(folder=folder, file=name, text=text):
                self.fresh()
                self.edit(folder, name, change)
                self.stops(text=text)

    def test_fewer_trials_than_registered(self):
        for folder, text in (("m2_delayed_a", "p2: 99 trials, not 100"), ("m3a_counter", "m3a_counter: 99 trials, not 100")):
            with self.subTest(folder=folder):
                self.fresh()
                last = {}

                def change(rows):
                    last.update(rows.pop(max(k for k, r in enumerate(rows) if r["case"] == "p2" and r["protocol"] != "hold")))

                def fix(s):
                    s["trials"] -= 1
                    s["overlapped"] -= 1
                    for k in (last["state0"], last["state1"]):
                        s["states"][k] -= 1
                self.edit(folder, "trials.csv", change)
                self.edit(folder, "summary.json", lambda x: fix(x["handler"] if folder == "m3a_counter" else next(s for s in x if s["case"] == "p2")))
                self.stops(text=text)

    def test_old_files(self):
        first = mn.read_csv(os.path.join(self.res, "m1_old_files", "detections_I.csv"))[0]["case_id"]
        for x in "IM":
            self.edit("m1_old_files", f"detections_{x}.csv", lambda rows: rows.__setitem__(slice(None), [r for r in rows if r["case_id"] != first]))
        self.stops(text="m1_old_files: not 120 files")
        path = os.path.join(self.res, "m1_old_files", "compare.txt")
        for old, new, text in (("mode E:", "mode X:", "compare.txt: modes not complete"),
                               ("mode I: 176 labels, byte-identical to results/detections.csv: True",
                                "mode I: 176 labels, byte-identical to results/detections.csv: False", "mode I does not give the published results")):
            with self.subTest(text=text):
                self.fresh()
                with open(path, encoding="utf-8") as fh:
                    t = fh.read()
                self.assertEqual(t.count(old), 1)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(t.replace(old, new))
                self.stops(text=text)

    def test_overlap_in_a_rehearsal(self):
        self.edit("m2_delayed_a", "run.json", lambda x: x.update(serial=True))

        def change(rows):
            for r in rows:
                r.update(start1_ms="10.5", end1_ms="60.5", overlap_ms="-0.5")
            rows[0].update(start1_ms="9.5", end1_ms="59.5", overlap_ms="0.5")
        self.edit("m2_delayed_a", "trials.csv", change)
        self.stops("--rehearsal", text="p2, trial 0: two calls overlap in a rehearsal")

    def test_unknown_case(self):
        self.edit("m2_delayed_a", "summary.json", lambda x: next(s for s in x if s["case"] == "n1").update(case="zz"))
        self.edit("m2_delayed_a", "run.json", lambda x: x["parameters"].update(cases=["zz" if c == "n1" else c for c in x["parameters"]["cases"]]))
        self.edit("m2_delayed_a", "trials.csv", lambda rows: [r.update(case="zz") for r in rows if r["case"] == "n1"])
        self.stops(text="m2_delayed_a: unknown case zz")


if __name__ == "__main__":
    unittest.main()
