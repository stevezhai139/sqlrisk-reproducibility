# sqlrisk — artifact

Anonymized artifact for the submission *"Detecting Engine-Induced Deadlocks in SQL Stored
Procedures with an Execution-Validated Benchmark"*. It contains the analyzer, the corpus and
its generator, the live-PostgreSQL oracle harness, the recorded results, and the scripts that
turn those results into the paper's tables and figure.

## What is here

| Path | Content |
|---|---|
| `ir/`, `frontend/`, `analyzers/` | SP-CPG intermediate representation, the PL/pgSQL and T-SQL frontends, the structural analyzers, and the implicit-edge layer (`analyzers/implicit.py`, `frontend/schema_pg.py`) |
| `corpus_pg/` | the 15 hand-authored PL/pgSQL base cases (labels in structured headers; oracle directives in `-- ORACLE_*` comments) |
| `corpus/` | T-SQL renderings of six base cases (p1–p6) |
| `corpus_gen/` | the 120 generated files: each base case plus seven label-preserving transform chains |
| `corpus_real/` | ten third-party procedures used for the exploratory scan, with provenance and licences (`corpus_real/DATA_SOURCES.md`) |
| `gen_corpus.py` | deterministic corpus generator (seed 20260813) |
| `sanity_gate.py` | the precondition gate (176 checks) |
| `scorer.py` | per-procedure detections and the benchmark aggregate |
| `oracle_pg.py` | live-PostgreSQL oracle (deadlock cases: two barrier-synchronised workers, 100 trials each; trigger-cascade and trigger-control cases: a single `CALL`) |
| `scan_real.py` | exploratory scan of `corpus_real/` |
| `compare_tools.py` | sqlfluff comparison on the same files |
| `make_paper_tables.py`, `make_paper_figs.py` | tables and figure from `results/` |
| `results/` | recorded outputs of the run of record, plus three oracle shakedown logs; the pg_partman scan was re-recorded on 8 October 2026 after a parser fix, and `tool_compare.csv` on 27 October 2026 after two p14 comment lines were translated (`PREREGISTRATION.md`, "Deviations", items 10 and 11) |
| `paper/generated/` | the generated tables and figure as used in the paper |
| `kst_cases/` | the cases of the second amendment: a deadlock case with an internal COMMIT, six near-miss controls, copies of the four base cases that deadlock, and a TPC-C schema with ten foreign keys, its data and the five HammerDB procedures; `manifest.csv` lists the 26 pairs |
| `analyzers/modes.py`, `frontend/lock_ops.py` | the modes E (only the locks that statements request) and M (PostgreSQL's lock modes, COMMIT and ROLLBACK); mode I is the default and the version of the submission. The paper calls E, I and M the basic, extended and refined version |
| `ablation_kst.py`, `proof_old_files.py` | what the three modes report for every pair of the manifest, and on the 120 generated files |
| `oracle_kst.py`, `kst_server.sh` | the live runs of the second amendment, on a PostgreSQL server of their own |
| `tests/` | regression tests (31), tests of the modes (97) and of `oracle_kst.py` (21) |
| `PREREGISTRATION.md` | the preregistration, its first amendment, and the deviations from it |
| `PREREGISTRATION_AMENDMENT_2.md` | the second amendment, committed before its first measurement; its results are added after the official run |

## Scope, stated plainly

- The live oracle covers the deadlock and trigger cases only: six of the fifteen base cases,
  48 of the 120 files (four deadlock families, the trigger cascade, and the safe trigger
  control). Labels of the other nine base cases are fixed by construction (hand-authored
  fixtures plus label-preserving transforms); oracle protocols were preregistered for them but
  have not been run (see `PREREGISTRATION.md`, "Deviations").
- Detection of every structural positive is enforced by `sanity_gate.py` as a precondition, so
  recall on the generated corpus is construction-validated and is not a field estimate.
- The T-SQL frontend is exercised on six base cases (`corpus/`) and two real procedures; the
  four later structural checks and the implicit-edge layer are exercised on PL/pgSQL only.
- Deadlock hit counts depend on thread interleavings; a rerun of the oracle confirms or refutes
  each case but will not reproduce the recorded counts digit for digit.
- In the key-update case (p14) p14a's `GROUND_TRUTH` header describes the analyzer's
  table-level cycle (personnel and teaching_log through the foreign-key and cascade edges);
  its `ORACLE_NOTE` describes the run-time cycle the oracle reproduces: two parent rows,
  key-shared by one worker and key-updated by the other in opposite orders.

## Requirements

Python 3.14, PostgreSQL 16.9 (oracle only). Pinned packages are in `requirements.txt`:

    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt

## Reproducing the paper's numbers

All commands run from the repository root, with the virtual environment active.

| Paper item | Command | Output (recorded copy in this repository) |
|---|---|---|
| regression tests | `python3 -m pytest tests -q` | `128 passed, 1 skipped`; with a server of its own (`bash kst_server.sh start`, then `eval "$(bash kst_server.sh env)"`) `149 passed` |
| corpus (120 files) | `python3 gen_corpus.py --wave 2` | `corpus_gen/`, `results/corpus_manifest.csv` (byte-identical on regeneration) |
| gate (176 checks) | `python3 sanity_gate.py` | `TOTAL pass=176 fail=0 (120 files)` |
| Table 2, Fig. 2 (oracle) | `createdb sqlrisk_oracle` then `python3 oracle_pg.py --dsn "dbname=sqlrisk_oracle" --force` | `results/oracle_labels.csv` (48 rows; `--force` overwrites the recorded run) |
| Table 1 (benchmark) | `python3 scorer.py` | `results/detections.csv`, `results/benchmark.csv` |
| Table 3 (TPC-C scan) | `python3 scan_real.py --set tpcc_pg` | `results/real_scan_tpcc_pg.csv` |
| other real code | `python3 scan_real.py --set pgpartman`; `python3 scan_real.py --set adventureworks_tsql --dialect tsql` | `results/real_scan_pgpartman.csv`, `results/real_scan_adventureworks_tsql.csv` |
| Table 4 (linter) | `python3 compare_tools.py` | `results/tool_compare.csv`, `paper/generated/tab_compare.tex` (sqlfluff 4.3.0) |
| tables and figure | `python3 make_paper_tables.py`; `python3 make_paper_figs.py` | `paper/generated/` (the figure PDF differs only in its embedded creation date) |

Everything except the oracle is deterministic and needs no database. The oracle builds a fresh
schema per case from the case file itself, seeds it, and runs the declared protocol; it refuses
to overwrite `results/oracle_labels.csv` unless `--force` is given.

`results/oracle_v1_shakedown*.log` are the three shakedown runs that preceded the run of
record (13 August 2026). They are kept because they show what was learned from the live engine
before the protocols were fixed: the first run failed on setup; in the second the foreign-key
case produced no deadlock (a non-key update of the parent row is compatible with the child's
key-share lock, so the case was rewritten to delete the parent); the third confirmed it, and the
foreign-key violation noise (SQLSTATE 23503) was first observed there.

## Table 4 in detail: what the linter reads, and the rule mapping

The paper's Table 4 runs sqlfluff 4.3.0 (`dialect=postgres`, default configuration) over the
120 corpus files and the five TPC-C procedures (`compare_tools.py`). The paper summarizes the
points below in one paragraph; until 27 October 2026 they sat in a note under the table.

- sqlfluff's postgres dialect parses each dollar-quoted routine body as a single string literal,
  so no statement inside a body is linted; its rules see only the statements outside the bodies.
- *Risk-class flags* count files with a finding from a rule that targets one of our risk
  classes. By our mapping these are AM08 and CV12, which flag an explicit `JOIN` without an `ON`
  or `USING` clause; neither inspects comma-separated `FROM` lists, the form our cartesian cases
  take. Reviewed and left out: PG01/PG02 (DDL lock duration, not lock-order cycles; off by
  default), ST05 (subqueries in `FROM`/`JOIN`), ST11 (unused join), CV09 (blocked words, empty
  by default).
- *Non-layout flags* count files with any finding outside sqlfluff's layout (`LT`) family.
- The base file of the two-worker deadlock case p2 (`corpus_gen/p2_deadlock_order__base.sql`)
  passes with zero findings.
- SQLCheck and TSQLLint are compared by their documented rule lists, and for one TSQLLint rule by
  its source:
  - SQLCheck's rule set contains no concurrency or procedural-risk family; its nested-subquery
    check, which fires on any nested `SELECT`, correlated or not, covers our
    correlated-subquery class.
  - TSQLLint has no lock-order or deadlock rule. Its delete-where and update-where rules match
    our missing-`WHERE` DML class, its disallow-cursors rule flags any cursor, leaking or not,
    and its join-keyword rule flags every comma join. That rule is not in TSQLLint's README rule list;
    it is defined in `source/TSQLLint.Infrastructure/Rules/JoinKeywordRule.cs`. The T-SQL
    renderings of six base cases are in `corpus/`.

## Third-party code

`corpus_real/` and `kst_cases/tpcc/hammerdb_procs.sql` (the five HammerDB procedures, unchanged)
redistribute small excerpts of third-party code for analysis only; each file
carries its source URL, licence, and retrieval date in its header (HammerDB: GPL-3.0;
pg_partman: PostgreSQL License; AdventureWorks sample scripts: MIT). The rest of this
repository is the authors' own work.

## Use of generative AI

Parts of the analysis scripts were written with the assistance of a generative AI system and
reviewed by the authors; see the disclosure in the paper.
