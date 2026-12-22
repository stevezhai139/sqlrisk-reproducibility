# Mutation check of make_numbers.py, 21 December 2026 (TEST, before the official run)

`make_numbers.py` turns the results of 21 December into numbers of the paper and of the response, and
`check.txt` applies the decision table of section 7 of the amendment. Its tests are in
`test_make_numbers.py`. This check asks whether the tests notice a wrong program. It does not change
`make_numbers.py`: md5 e8c93440a70d2427bdb67fb5d861bf70 before and after, the same as in commit ecb02a1.

## Method

`mutation/mutnum.py` makes one change at a time in a copy of `make_numbers.py` and runs the whole test
file on it (`python3 -B -m unittest -f test_make_numbers`, 120 s limit). Changes: every comparison and
arithmetic operator swapped (`<` with `<=` and `>`, `==` with `!=`, `+` with `-`, and so on), `and` with
`or`, `not` removed, `in` with `not in`, `True` with `False`, every whole number up to 1000 raised and
lowered by one, and every call of `need()`, `flag()`'s check and `agree()` replaced by `pass`. Changes that
do not compile and changes that give the same file twice are dropped: 608 mutants of 752 candidates.
A mutant is killed when a test fails or the run errors; it survives when every test passes.
`mutation/mutlist.py` lists the survivors with the changed token. Python 3.14.

## Results

| Round | Tests | Killed | Survived |
|---|---|---|---|
| 1, tests of commit ecb02a1 | 36 | 408 | 200 |
| 2, with 31 new tests | 67 | 587 | 21 |
| 3, with one more assertion | 67 | 588 | 20 |
| 3 repeated in this repository's layout | 67, of which 7 skip | 585 | 23 |
| 4, with a test of results without measurement 1 | 68 | 588 | 20 |
| 4 repeated in this repository's layout | 68, of which 7 skip | 588 | 20 |

The 200 survivors of round 1 were of four kinds:

- guards that stop on a wrong input but had no test that gives them that input (43 calls of `need()`
  and `agree()`, for example the registered pause in each case, the ten hold trials of 3a, the limit of
  1,500 trials of a pair, the time zone of `--commit-date`, a case missing in a run without `--partial`);
- values at a threshold of the decision table that no test reached: exactly 459 and 458 valid trials,
  100 and 99, 50 and 49 deadlocks of a base case, a counter with exactly 50 hits, a pair with exactly one
  deadlock (`pairs.dead` would have counted only pairs with two or more), an overlap of exactly 0.2 ms;
- lines of `check.txt` that no test read: the totals against the predictions, which cells and which rule
  each difference is filed under, the notes on h1, on runs with different code and on pairs run before
  measurement 1 ended, and the counts of trials with too little overlap, with an error, and with an order
  that DELIVERY did not deliver;
- the formats of the printed times and of the excluded rate, which the tests had only met with whole numbers.

The new tests are the classes `Helpers`, `Mutants` and `MoreStops` at the end of `test_make_numbers.py`,
with four new settings of the invented world (`errors`, `hold_rows` with `undelivered`, and
`pair_valid`, `pair_errors`, `pair_undelivered`); with their defaults the world writes the same files as
before. Every expected value in them was worked out by hand before the run, for example the excluded
rate 1 − 0.01^(1/n): 8.8 % for n = 50, 4.6 % for 100, 1.1 % for 458 and 1.0 % for 459.

**No error was found in make_numbers.py.** All new expectations held on the first run except two
assertions that were wrong in the tests themselves: the words "only DEFER" also stand in the header of
the table of warnings (line 563) and in the text of rule m_misses (line 65), so the tests now count only
lines that begin with them (line 599).

Round 2 left one survivor that is not equivalent: m0526 changes line 680 from
`if not rep.rules and not rehearsal:` to `... or not rehearsal:`, which would print "none" under the
heading of the decision table although a row applies. One assertion in the test of the predicted world
now reads the text between the last row that applies and the next heading; round 3 killed m0526.

## The 20 survivors, and why none of them can change a value

Equivalent in every run that can happen:

| Mutant | Line | Change | Why it cannot matter |
|---|---|---|---|
| m0047 | 147 | `<= 0.0011` to `< 0.0011` | the JSON median is taken over the unrounded times and the CSV keeps three decimals (ablation_kst.py:151, :175), so the medians differ by at most 0.0005 ms |
| m0079 | 190 | `< 0.0021` to `<= 0.0021` | the runner rounds overlap_ms from the same three-decimal times that the CSV keeps (oracle_kst.py:231), so the two differ by at most 0.0005 ms |
| m0109 | 211 | `< 0.00051` to `<= 0.00051` | the runner rounds each delay to three decimals (oracle_kst.py:227), so it differs from the seed by at most 0.0005 ms |
| m0302 | 409 | `<= 0.0011` to `< 0.0011` | follows from line 147: if every cell agrees within 0.0011 ms, so do the medians |
| m0606 | 409 | the guard removed | the same: the guard on line 147 already implies it |
| m0236 | 344 | `v >= 1` to `v > 1` when the time is rounded up | differs only at v = 1.0, where both give 1.0 |
| m0211 | 313 | `trials * 3 // 2` to `trials * 3 / 2` | 150 either way for the registered 100 trials per direction; odd numbers only in a rehearsal |
| m0083 | 191 | `overlap < 0` to `overlap <= 0` in a rehearsal | serial runs are refused without `--rehearsal`; and an overlap of exactly 0.000 ms |
| m0267 | 375 | `<=` to `<` between two sets of folders | differs only if the results hold both m1 folders and nothing else |

Cosmetic, in text that people read and no number:

| Mutant | Line | Change |
|---|---|---|
| m0447, m0448 | 599 | the reason of an "only DEFER" answer is cut at 399 or 401 characters instead of 400 |
| m0464, m0465 | 616 | the first message of a control that deadlocks is cut at 599 or 601 characters instead of 600 |
| m0498, m0499 | 650 | the same for the first message of a wait in the hold test |
| m0511, m0512 | 662 | the same for the first message of a deadlock in a pair |
| m0534, m0535, m0536 | 709 | `numbers.json` indented by 0 or 2 instead of 1, or non-ASCII characters escaped; a JSON reader gets the same values |

## Where the check was run, and how to repeat it

Rounds 1 to 3 ran in the working folder of the revision, which also holds the rehearsal of
20 December 2026 and the draft of the letter to the reviewers; there all 67 tests run. Neither is in
this repository, so here seven tests skip (five of class Fill, two of class Real). The same 608
mutants, run in this repository's layout with the copy of the tool in `mutation/`, give 585 killed
and 23 survived: the 20 above and three more, m0304 and m0305 (line 413) and m0309 (line 416). These
lines handle results without the folders of measurement 1. Only the two tests of class Real reached
them, because the rehearsal has no such folders. Round 4 adds `test_results_without_measurement_1`,
which removes both folders from the invented world; with it the repository's layout also gives
588 killed and 20 survived, the same 20 as the working folder.

To repeat: make a folder X that holds X/numbers with copies of the `.py` and `.md` files of
`kst_numbers/`, and a link to every other top-level entry of the repository except `.git`. Then run
`SQLRISK_PYTHON=<Python of the analyzer> python3.14 -B -I kst_numbers/mutation/mutnum.py X OUT 8`.
Use Python 3.14: the numbering of the mutants depends on the version, because `tokenize` splits
f-strings into tokens from Python 3.12 on. `mutation/mutlist.py S` lists the survivors with the
changed token; it expects S/mutnum.py, the source folder S/mw and the results S/mutnum_out.

## Files

- `test_make_numbers.py`: 985 lines, 68 tests (before: 574 lines, 36 tests).
- `mutation/mutnum.py`, `mutation/mutlist.py`: the tools.
- `mutation/results_round1.tsv` to `results_round4.tsv`: one line per mutant (id, kind, line,
  token before, token after, verdict, seconds); `survivors_round2.tsv` to `survivors_round4.tsv`:
  the survivors with the changed token shown in its line.
- `mutation/results_round3_repo.tsv`, `results_round4_repo.tsv` and the matching
  `survivors_round3_repo.tsv`, `survivors_round4_repo.tsv`: the repeats in this repository's layout.
