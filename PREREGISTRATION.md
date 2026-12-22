# Preregistration — benchmark v1 and PostgreSQL oracle

**About this file.** This is an English translation of the project's preregistration, with
personal names removed for the double-blind review; `README.md` says who the lead author is. The
original was written in Thai and committed to the project's private version history on **13
August 2026, 12:45 (UTC+7)**, before the first oracle run of the same day; its first amendment
was committed on **1 September 2026, 13:43 (UTC+7)**. A second amendment is in
`PREREGISTRATION_AMENDMENT_2.md`. The translation keeps the original structure and content,
including plans that were not carried out. The section "Deviations from this preregistration" at
the end was written on 2 October 2026, after the run of record, and lists where the reported
study departs from the plan; items 10 to 16 were added later and carry their dates, and items 2,
5, 10 and 11 were corrected or extended on 22 December 2026. Citations marked TO-VERIFY were
unverified at the time of writing and are kept as written.

Original heading: "benchmark v1 + PG oracle (v2 — decisions D1–D4 entered 13 August 2026; locked
once the lead author has read this version through)".

Rules of the document (the same discipline as the authors' previous study): the preregistration
is locked before the full run; changes are made only through dated amendments; every number in
the paper comes from the run of record. The oracle is
the third pillar of the contribution: labels are established by execution, not by human
inspection.

## 1. Corpus v1 (decision D1)

**Strategy.** All cases in v1 are authored by the project, which gives full control over the
labels; real-world procedures are an extension and a limitation, to be declared as such under
threats to validity.

**Size: a variant-grid design** (Juliet-style: the count follows from the grid rather than being
chosen freely). Per risk type: **3 base scenarios × 4 variant combinations = 12 per type**
(declared axes: surface renaming, nesting depth, risk hidden in a branch, statement form), so
12 × 12 types = 144 positives. **Staged**: wave 1 = 6 per type, to run the whole pipeline end to
end first; wave 2 fills the grid to 12 per type through a dated amendment (decision of
13 August 2026: "as large as possible", de-risked by staging).

Controls: a **shared safe pool of about 30 procedures** (set-based patterns in the style of
Celko, plus a safe twin of every base scenario differing from the positive at one point), shared
by all detectors, so false positives are measured on n = 30 per detector (0 false positives gives
a rule-of-three upper bound of about 10%). Total about **96 procedures** for wave 1.

Claim levels, declared in advance: per type, descriptive with a Wilson interval (n = 6 gives a
lower bound of about 0.61 at 6/6); inferential claims on the pooled set (66) and on a paired
McNemar test of the implicit layer ON versus OFF over 18 deadlock pairs. (Full rationale and
the origin of these numbers: the project discussion of 13 August 2026.)

**Structure:** nine tier-1 core risks plus two implicit variants.

| Risk | Detected by | Analyzer status (13 Aug) | Planned positives / controls |
|---|---|---|---|
| deadlock (explicit) | wait-for cycle | done | 6 / twin in pool |
| deadlock (FK-implicit) | augmented graph | done | 6 / twin in pool |
| deadlock (trigger-implicit) | augmented graph | done (no case in corpus yet) | 6 / twin in pool |
| recursive-CTE non-termination | bound check | done | 6 / twin in pool |
| trigger-cascade non-termination | triggering graph | done | 6 / twin in pool |
| data-dependent non-termination | DEFER routing | done | 6 / twin in pool |
| cartesian blow-up | bridge count | done | 6 / twin in pool |
| N+1 | row loop + keyed query | done | 6 / twin in pool |
| N+1b correlated subquery per row | to be written (decision D4) | to build | 6 / twin in pool |
| missing-WHERE DML | to be written | to build | 6 / twin in pool |
| RBAR (row-by-row DML) | to be written | to build | 6 / twin in pool |
| cursor/loop resource leak | to be written | to build | 6 / twin in pool |

Full target: about **144 positives + a shared pool of about 50 = about 194 procedures**
(wave 1: about 72 + 30).

**Open question for D1 at the time of writing:** is 5 + 3 per type acceptable (adjustable to
3 + 2 if time is short, or 8 + 5 for denser coverage)? Settled by decision D1 in Section 5.

## 2. Oracle protocols per risk (decision D3: trial counts and timeouts)

Principle: every label must be **observed on a real engine**, by at least one mechanism per type.

| Risk | Oracle protocol (PostgreSQL 16) | Positive iff |
|---|---|---|
| deadlock, all kinds | two sessions run the procedure pair concurrently with randomized jitter (PCT-style; Burckhardt et al., ASPLOS 2010, TO-VERIFY); **N = 100 per pair from the formula N = ⌈ln α / ln(1 − p_min)⌉ with declared p_min = 0.05, α = 0.01**; report the empirical hit rate | SQLSTATE **40P01** observed at least once |
| recursive-CTE non-termination | seed contains a cycle; `statement_timeout = max(2 s, 20 × median runtime of the safe twin)` (a rule, not a free number; calibrated first) | timeout, or more than 10^6 rows |
| trigger cascade | issue the initial write | PostgreSQL error **54001** (stack depth; the engine cap that masks the non-termination) |
| data-dependent non-termination | run two seeds: terminating (must finish) and adversarial (predicate does not decrease) | finishes and does not finish, respectively, confirming the semantic label |
| cartesian blow-up | `EXPLAIN (FORMAT JSON)` against the bridged twin | row-estimate ratio ≥ 100× (or runtime blow-up) |
| N+1 | count statements through `pg_stat_statements` against the set-based twin | count ≈ rows + 1 versus O(1) |
| missing-WHERE DML | run on a seeded table | affected rows = whole table |
| RBAR | iterations from a loop counter or log against the set-based twin | iterations ≈ rows |
| cursor leak | `pg_cursors` after the procedure exits | a cursor remains open |

Guards for all protocols: run inside a transaction with ROLLBACK, or in a temporary database per
case; deterministic seeds.

## 3. Metrics and acceptance (decision D2)

**Choice of metrics (decision of 13 August 2026).** Precision, recall and F per class are the
convention of defect-detection evaluation (F-measure: van Rijsbergen; SQLCheck reports the same
set) — citations TO-VERIFY when the related work is written. Codd and Date are not applicable
here (they define model correctness, not detector quality); Celko is the source of the
safe-corpus patterns.

- **Sanity gate** (replacing an earlier macro-F1 ≥ 0.80 threshold, which was arbitrary and too
  low for deterministic checks): recall = 1.0 on the base scenarios of every decidable type;
  anything lower is a bug to fix, not a research result.
- **The research result:** the degradation curve of recall along the variant axes (nesting,
  burial, form) per type, with Wilson intervals.
- **False positives on the safe pool (n ≈ 50):** target 0; **gate ≤ 10%**, grounded in the
  practitioner literature on false-positive tolerance (Coverity: Bessey et al., CACM 2010, about
  20–30% as the ceiling beyond which tools are abandoned; Johnson et al. 2013) — exact
  references TO-VERIFY.
- **Comparative criterion (stronger than an absolute one):** head-to-head with SQLCheck on the
  overlapping types, plus a table of cross-object types on which per-statement tools have recall
  0 by construction.
- **Headline delta:** deadlock detection with the implicit layer ON versus OFF, paired exact
  McNemar test (at least 18 pairs at wave 1, 36 at wave 2).
- **Routing accuracy:** semantic cases route to DEFER (they are not decided structurally).
- The earlier escape hatch stays: if the language-model stage of the follow-up study performs
  poorly, it is reframed as a study of failure modes.

## 4. Run-of-record protocol

The lead author runs every official run; `results/` is append-only; the environment is pinned
(PostgreSQL 16.x, Python, `pip freeze` into `environment-lock.txt`); seeds are fixed for both
scheduling jitter and corpus generation; every number in the paper comes from
`results/benchmark.csv` and `results/oracle_labels.csv` only.

## 5. Decisions of 13 August 2026

- **D1** staged maximum: grid 3 × 4 = 12 per type (wave 1 = 6 per type first) plus a pool of 50.
- **D2** sanity gate with recall 1.0 on base scenarios, degradation curve, false positives
  ≤ 10%, and head-to-head with SQLCheck; the arbitrary macro-F1 threshold is dropped.
- **D3** N = 100 from the formula (p_min = 0.05, α = 0.01); timeouts follow the rule
  20 × safe twin.
- **D4** four new analyzers: missing-WHERE, RBAR, cursor leak, and **N+1b correlated subquery**
  (the only construct on the candidate list that is tier 1: decidable and with an oracle). Other
  constructs (HAVING / GROUP BY / nested-join style) are tier-2 smells without an execution
  oracle and stay out of scope. **Organising principle: risk-first, not construct-first, because
  every tier-1 risk must be provable by execution.**

## Amendment (1 September 2026): oracle protocol for p14, key-update cascade deadlock

Harness: `ORACLE_ARGS` is extended to accept `|`, meaning a sequence of CALLs of the same
procedure inside one transaction per worker (a two-lock cycle needs two acquisitions; a single
template behaves as before).

Protocol for p14: worker 0 runs `log_teaching(C_odd)` then `log_teaching(C_even)`, taking KEY
SHARE on two parent rows in that order; worker 1 runs `migrate_identity(C_even)` then
`migrate_identity(C_odd)`, a primary-key UPDATE (FOR UPDATE plus a cascade rewrite of three
child rows per parent) in the opposite order. Expected: 40P01. SQLSTATE 23503 is accepted noise
(the migration commits before the insert; the same class as p7). N = 100 by the same formula
(p_min = .05, α = .01). Seeds: personnel C1..C300 with three child rows per parent; every trial
uses a fresh odd/even pair, never reused across trials. Criterion: confirmed iff hits ≥ 1.

---

## Deviations from this preregistration (recorded 2 October 2026; items 10 to 16 added later)

Written after the run of record (1 September 2026). These are departures from the plan above
that were not recorded as dated amendments at the time they were made.

1. **Corpus shape.** Planned: 12 risk types × (3 base scenarios × 4 variant combinations) and a
   shared safe pool of 30–50 procedures. Run of record: 15 base cases (12 structural positives
   across nine risk types, one semantic routing case, two controls), each in eight variants (the
   base plus seven transform chains built from renaming, burial, and nesting) = 120 files and
   176 checks. Controls are the two control cases plus a safe twin for four of the positives
   (six control procedures per variant, 48 checks), not a safe twin for every base scenario and
   not a pool of 30–50 procedures. The move from
   wave 1 to this design was not recorded as an amendment.
2. **Cases added after the preregistration.** The trigger-swap case (p15) and the key-update
   cascade case (p14) were added on 13 August 2026, about three hours after the preregistration
   was committed, without an amendment; the amendment above gave p14 its run protocol. (Corrected
   on 22 December 2026: this item said that p14 was added with the amendment.) The swap check,
   which finds p15, was written on the same day together with this case; decision D4 had named
   four other new checks. The foreign-key case (p7) was changed on the same day: its first
   version changed the customer without changing the key and gave no deadlock in 600 test trials,
   so this statement was replaced by a DELETE (`results/README.md`). Errors in four cases were
   also repaired on that day: p2 got its table definitions, the key of `orders` in p7 became
   `serial`, and the trigger functions of p8 and p9 got a `RETURN NEW`.
3. **Oracle coverage.** The oracle was run for the four deadlock families, the trigger cascade,
   and the safe trigger control only: six of fifteen base cases, 48 of 120 files. The protocols
   planned for recursive-CTE and data-dependent non-termination, cartesian blow-up, N+1,
   missing-WHERE DML, RBAR, and cursor leaks have not been run; those labels are fixed by
   construction.
4. **Trial count.** The formula gives ⌈89.8⌉ = 90 trials for p_min = 0.05, α = 0.01. N = 100 was
   the preregistered and executed count; it exceeds the bound rather than equalling it.
5. **Analyses not carried out.** Precision and F per class, Wilson intervals, per-axis
   degradation curves, the paired McNemar test of the implicit layer ON versus OFF, and the
   head-to-head with SQLCheck were not performed. The paper reports gate-enforced detection
   counts, control false positives, DEFER routing, oracle confirmations with hit ranges,
   differentiator tests showing that the unaugmented graph misses the three lock mechanisms, and
   a comparison with sqlfluff 4.3.0.
6. **Foreign-key violation noise.** For the FK case (p7) the 23503 noise was first observed in
   the shakedown runs of 13 August 2026 and then recorded in the case header; for p14 it was
   declared in the amendment, which was committed together with that case's first recorded run.
7. **Environment pin.** The planned `environment-lock.txt` was not produced; `requirements.txt`
   was written on 2 October 2026 from the virtual environment used for the runs.
8. **Seeds.** Corpus generation is fully seeded and regenerates byte-identically. The oracle's
   jitter generator is seeded, but thread interleavings are not reproducible, so hit counts vary
   between runs.
9. **Lock record.** The original states that it locks once the lead author has read it through,
   and its file name carried the word "draft"; the commit of 13 August 2026 is the only record
   of the lock.
10. **Parser fix and re-scan (8 October 2026).** The frontends now strip `/* ... */` and trailing
    `--` comments before parsing (`frontend/common.py`, called from `frontend_pg.py`,
    `frontend_tsql.py` and `schema_pg.py`; `tests/test_block_comments.py`). Only
    `corpus_real/pgpartman` contains block comments; its scan was rerun, and two verdicts changed
    from clean to non_termination (DEFER). The 23 earlier tests still pass (31 with the new
    file); the sanity gate, `results/benchmark.csv`, `results/detections.csv`, the TPC-C and
    AdventureWorks scans and `results/tool_compare.csv` re-derive unchanged. The same day, one
    comment line in the p14 case headers was translated to English, and in another the word
    "Thai-" was taken out (no SQL changed; the oracle strips comment lines). On 22 December 2026,
    an invented personnel code in the translated line was replaced by another one, an example of
    such a code in the next line was taken out, and the explanation of such codes was replaced by
    one that says less (`README.md`, "Notes on the recorded results").
11. **Linter output re-recorded (27 October 2026).** The p14 comment line translated in item 10 is
    two characters longer in English (81 characters, over sqlfluff's limit of 80). A rerun of
    `compare_tools.py` in this repository therefore adds one line-length (LT05) finding to each of
    the four renamed p14 variants and no longer reproduced `results/tool_compare.csv` byte for
    byte. In the other four variants the number stays the same, because the second changed line
    became five characters shorter and no longer exceeds the limit. The file was re-recorded here:
    631 findings instead of the run of record's 627. Table 4 of the submitted version is unchanged.
12. **Run of the second amendment one day early (21 December 2026).** The amendment planned the
    official run for 22 December 2026. It took place on 21 December 2026, from 12:31 to 13:06
    (UTC+7). The cases, the programs, the commands, their order and the numbers of trials were
    those of the amendment. On that day, all of its measurements were run and none was repeated.
    The longer pause of its section 7 was not needed. On 22 December 2026, the commands were run
    again, only to test `README.md`; the paper uses no number from these tests.
13. **What the final paper reports (22 December 2026).** Items 5 and 11 describe the paper as it was
    submitted for review. The final paper no longer has the table of detections per category, the table
    of the TPC-C scan without foreign keys, and the comparison with sqlfluff; their outputs stay in
    `results/`, and `paper/SUBMITTED_VERSION.md` explains them. The comparison with and without the
    added locks was carried out under the second amendment, on five deadlock cases, six controls and
    the 15 pairs of TPC-C procedures, and without a statistical test (section 7 of the amendment).
    The second amendment also asks for DEFER in every table (section 2). Table III shows only warnings.
    The refined version also gave a DEFER beside its warning on p15 and n4, and a DEFER without a
    warning on two calls of NEWORD, which Section VI names. The column `deferred` of
    `results/kst/m1_modes/ablation_kst.csv` holds them all.
14. **Earlier recorded runs (added 22 December 2026).** The file `results/oracle_labels.csv` was
    first committed in the private repository on 13 August 2026, with the results of the third
    test run (its log is `results/oracle_v1_shakedown3.log`), and then three times on 1 September
    2026, each time with a new run: at 13:23, 13:43 and 14:36. Table I reports the last one. The
    earlier ones had six variants of each case and were replaced, although section 4 calls
    `results/` append-only. The last one was made after the corpus had grown to eight variants.
    On 13 August and at 13:23 the six files of p14 were skipped, because p14 had no run protocol
    yet. In these four runs, every file that was run behaved as expected. In the runs of 13:23
    and 13:43, the numbers of trials with a deadlock, of 100, were 4 to 8 and 6 to 14 for p2, 1
    to 7 and 1 to 6 for p7, 5 to 12 and 5 to 18 for p15, and 6 to 12 for p14 (only at 13:43). The
    scan of the HammerDB procedures (`results/real_scan_tpcc_pg.csv`), which Section VI of the
    final paper uses, was also recorded three times on 1 September 2026, at 14:00, 14:25 and
    14:36. The analyzer was corrected on these procedures in between
    (`corpus_real/DATA_SOURCES.md`). The first scan gave no deadlock warning; those for NEWORD
    and DELIVERY appeared in the second. In the third, the cartesian blow-up warning for SLEV
    became a DEFER. `results/detections.csv` and `results/benchmark.csv` were replaced twice on
    that day.
15. **A wider sanity gate (added 22 December 2026).** The gate of section 3 was planned for the
    base files only. The recall on the rewritten copies was to be the research result, and up to
    10% false warnings on the controls were allowed. From its first version on, the gate covered
    all generated files, base files and copies, and allowed no warning on a control. The answers on
    the copies are therefore all correct by design, and no degradation curve could be measured. The
    header of `sanity_gate.py` calls this wider gate "locked in prereg"; that is wrong.
16. **Smaller departures (added 22 December 2026).** The axis "statement form" of section 1 was
    not built. Each case ran in a fresh schema with commits, not in a transaction with ROLLBACK
    or in a database of its own (section 2). From the two files that section 4 names, the final
    paper takes only Table I and the numbers of Section V on the same runs
    (`results/oracle_labels.csv`). Its other results come from `results/kst/`,
    `results/real_scan_tpcc_pg.csv` and `results/oracle_v1_shakedown2.log`.
