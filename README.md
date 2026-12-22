# sqlrisk: analyzer, benchmark and results

This repository belongs to the paper

> P. Apirukvorapinit and A. Reungsilpkolkarn, "Detecting Engine-Induced Deadlocks in SQL Stored
> Procedures with an Execution-Validated Benchmark," 19th International Conference on Knowledge and
> Smart Technology (KST 2027), Tokyo, Japan, March 2027.

sqlrisk reads PostgreSQL procedures, which are programs stored in the database, without running them. It
warns when two calls may deadlock: each holds a lock that the other one needs, and the server must cancel
one of them. It also counts the locks that the server takes by itself, for foreign-key checks, cascades
and triggers. The repository holds the analyzer, the benchmark, the programs that run the cases on a
PostgreSQL server, all results that the paper reports, and the preregistration.

**Repository:** https://github.com/stevezhai139/sqlrisk-reproducibility (its history shows the commit named below)

**Archived copy:** https://doi.org/10.5281/zenodo.25520921

## What the evidence covers

- The benchmark has 15 base cases, small examples of our own, and seven rewritten copies of each. The
  analyzer had to give the expected answer on all 120 files before anything was counted
  (`sanity_gate.py`). These answers are no evidence about real code.
- Six of the 15 base cases were run on a server. The expected results of the other nine rest only on how
  the cases were built.
- The refined version of the analyzer was written with knowledge of the new cases (the deadlock case h1
  and six controls, each made from a deadlock case by one change, after which it should not deadlock) and
  of the HammerDB procedures. It was not tested blind. The other two versions had also been corrected
  after a first scan of the HammerDB procedures, on 1 September 2026 (`PREREGISTRATION.md`, deviation
  14).
- HammerDB is a public load-test tool for databases. Its five procedures form 15 pairs, counting each with
  itself. Only the four pairs that at least one version of the analyzer warned about were run; the refined
  version warns about one of them. The other eleven were not run, so the runs cannot show whether the
  analyzer missed a deadlock there. The ten foreign keys of these runs are our declaration; HammerDB's own
  script declares none.
- The number of deadlocks in a run depends on timing, so a new run will not give the same counts. One
  deadlock confirms a deadlock case, and one deadlock in a control would refute our explanation of it. A
  run without a deadlock refutes nothing: on 1 September 2026, two of the eight files of p7 deadlocked in
  only 2 of 100 trials.

## Words of the paper and names in the code

| In the paper | In this repository |
|---|---|
| basic version: counts only the locks that the statements request | mode `E` (`analyzers/modes.py`) |
| extended version: also counts the added locks | mode `I`. It is the version that was submitted for review; `sanity_gate.py` and `scorer.py` use it |
| refined version: also reads the kind of each lock, a `COMMIT` and the branches of an `IF` | mode `M` |
| added lock: a lock that the server takes although no statement requests it | implicit edge: `analyzers/implicit.py` for `I`, `expand` in `analyzers/modes.py` for `M` |
| lock-order graph | wait-for graph or wait-for cycle in older comments, messages and case headers |
| swap check | `swap_instance_deadlock_risks` for `E` and `I`, `m_swaps` for `M` |
| RISK: a warning | `RISK` |
| DEFER: the tool cannot decide and leaves the question to the developer | `DEFER` for the deadlock checks of `M`, `DEFER_LLM` for the other checks. **No language model is called.** The second name comes from the plan of a later study, in which a language model would look at these questions |
| expected result | label; the lines `-- RISK:` in the case files. `-- SUBTYPE:` says whether the code alone shows the risk (`structural`), the deadlock needs an added lock (`structural_implicit`), the expected answer is DEFER (`semantic`, p4) or no warning is expected (`control`); `near_miss` marks the new controls n1 to n6 |
| order in code, foreign key, personnel case, course change | `p2`, `p7`, `p14`, `p15` |
| delayed trials, normal trials | protocols `delayed`, `normal` of `oracle_kst.py` |
| HammerDB pairs | kind `tpcc` in `kst_cases/manifest.csv` |
| TPROC-C, the workload of HammerDB that is derived from TPC-C | `tpcc` in the names of files and pairs, TPC-C in older texts |

## Where the numbers of the paper come from

| In the paper | Recorded result | Program |
|---|---|---|
| Table I; Section V, deadlocks in the 32 variants | `results/oracle_labels.csv` (1 September 2026): the smallest and the largest number of deadlocks over the eight files of a case | `oracle_pg.py` |
| Table II | `kst_cases/h1_*.sql`, `n1_*.sql` to `n6_*.sql`: the line `DIFFERENCE` names the one change | |
| Table III, answers | `results/kst/m1_modes/` | `ablation_kst.py` |
| Table III, trials; Section V, foreign-key errors in n1 and n3 | `results/kst/m2_delayed_a`, `m2_delayed_b`, `m2_normal_a`, `m2_normal_b` | `oracle_kst.py cases` |
| Table IV | `results/kst/m1_modes/`, `m3c_neword_delivery`, `m3c_other_pairs` | `ablation_kst.py`, `oracle_kst.py tpcc-pairs` |
| Section VI, the 120 old files | `results/kst/m1_old_files/compare.txt` | `proof_old_files.py` |
| Section VI, test of the counting, held locks | `results/kst/m3a_counter`, `m3b_hold` | `oracle_kst.py counter-check`, `tpcc-hold` |
| Sections VI and VII, the DEFER on two calls of NEWORD and its reason | `results/kst/m1_modes/ablation_kst.csv`, columns `deferred_only` and `deferred` | `ablation_kst.py` |
| Section VI, other checks | `results/real_scan_tpcc_pg.csv` | `scan_real.py --set tpcc_pg` |
| Section VI, analysis time | `results/kst/m1_modes/ablation_kst.csv` | `ablation_kst.py` |
| Section VII, early version of p7 | `results/oracle_v1_shakedown2.log`: six files with 100 trials each, no deadlock | an earlier version of `oracle_pg.py` (13 August 2026), which is not in this repository |

`kst_numbers/make_numbers.py` computes the numbers of Tables III and IV and of the live runs in Section VI
from `results/kst`. It takes each count from the summary of a run and again from its single trials, and
stops when the two differ. It writes `results/kst_numbers/`: `numbers.tex` for the paper, `numbers.json`
with the source of each value, and `check.txt`, which compares the results with the predictions of the
second amendment. It was made for the recorded run: it stops when the server is not PostgreSQL 16.9, when
the port is not 5441, or when a run is incomplete or has another seed or another number of trials.

No program of this repository makes Fig. 1. The figure is drawn in the LaTeX source of the paper, after
`corpus_pg/xobj/p15_adddrop_trigger_deadlock.sql`.

[`results/README.md`](results/README.md) describes the result files, and the columns of `trials.csv` and
`ablation_kst.csv`.

## Contents

| Path | Content |
|---|---|
| `ir/`, `frontend/`, `analyzers/` | the analyzer: control-flow graphs, the readers of PL/pgSQL and T-SQL, and the twelve checks. Four concern deadlocks and triggers: cycles of requested locks, cycles with added locks, the swap check, and triggers that write each other's tables. Eight look for other defects: a recursive query without a bound, a loop whose end depends on the data, a join without a condition, a query repeated for every row (two forms), changes made row by row, `UPDATE` or `DELETE` without `WHERE`, and a cursor that stays open |
| `corpus_pg/` | the 15 base cases in PL/pgSQL |
| `corpus/` | T-SQL drafts of six base cases (p1 to p6). They were never run and are not complete: some variables are not declared, and p1 and p6 use the PostgreSQL form `WITH RECURSIVE` |
| `corpus_gen/` | the 120 generated files: each base case and seven rewritten copies |
| `kst_cases/` | the new deadlock case h1, the controls n1 to n6, copies of the four old deadlock cases, and the HammerDB procedures with ten foreign keys; `manifest.csv` lists the 11 cases and 15 pairs |
| `corpus_real/` | ten procedures from other projects; [`DATA_SOURCES.md`](corpus_real/DATA_SOURCES.md) names their sources |
| `gen_corpus.py`, `sanity_gate.py`, `scorer.py`, `scan_real.py`, `compare_tools.py` | generate the 120 files, check the expected answers, count them, scan the procedures of other projects, run a linter |
| `ablation_kst.py`, `proof_old_files.py` | the answers of the three versions on the cases and pairs, and on the 120 files |
| `oracle_pg.py`, `oracle_kst.py`, `kst_server.sh` | the runs of 1 September and of 21 December 2026, and the server for the second one |
| `results/`, `kst_numbers/` | the recorded results, the program that turns those of 21 December into numbers of the paper, and a check of its tests (`kst_numbers/MUTATION_make_numbers_2026-12-21.md`) |
| `tests/`, `run_pg_lock_facts.sh` | tests of the analyzer and of the run programs. `run_pg_lock_facts.sh PYTHON FOLDER` starts a PostgreSQL server for a moment and compares the lock rules of `M` with it; `FOLDER` is a short path for the socket. For another installation of PostgreSQL, change `BIN` in its line 7 |
| `paper/`, `make_paper_tables.py`, `make_paper_figs.py` | tables and figure of the submitted version, which the final paper no longer has, and the programs that made them; see [`SUBMITTED_VERSION.md`](paper/SUBMITTED_VERSION.md) |
| `PREREGISTRATION.md`, `PREREGISTRATION_AMENDMENT_2.md` | the preregistration with its first amendment and the deviations, and the second amendment |

## Requirements

Python 3.14 (not 3.14.1, which networkx 3.6.1 excludes) and, for the runs, PostgreSQL 16. All recorded
runs used one MacBook Pro with an Apple M4 Pro processor, macOS 26, Python 3.14 and PostgreSQL 16.9.
Nothing was tried on Linux or Windows. For 21 December 2026, `run.json` records the versions. For 1
September 2026, `requirements.txt`, written on 2 October 2026 from the environment of these runs, names
Python 3.14, PostgreSQL 16.9 and the packages; the computer and macOS are named only here and in the
paper. `requirements.txt` fixes the versions of the six packages that the programs use, but not those of
the packages that they need in turn.

```bash
python3.14 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

All commands below run in the root folder of the repository with this environment active.

## Repeat the analysis (no database)

| Command | What it should show |
|---|---|
| `python3 -m pytest tests -q` | `128 passed, 1 skipped`; the skipped file needs a server |
| `python3 gen_corpus.py --wave 2` | writes `corpus_gen/` and `results/corpus_manifest.csv` again, byte for byte |
| `python3 sanity_gate.py` | `TOTAL pass=176 fail=0 (120 files)`; a file has one or two expected results (lines `-- RISK:`) |
| `python3 scorer.py` | writes `results/detections.csv` and `results/benchmark.csv` again, byte for byte |
| `python3 scan_real.py --set tpcc_pg` | writes `results/real_scan_tpcc_pg.csv` again, byte for byte; `--set pgpartman` and `--set adventureworks_tsql --dialect tsql` do the same for the other two scans |
| `python3 ablation_kst.py kst_cases/manifest.csv out/m1_modes` | the answers of Tables III and IV, as in `results/kst/m1_modes/ablation_kst.csv`; only the columns `time_ms_median` and `time_ms_all` differ |
| `python3 proof_old_files.py out/m1_old_files` | the same files as `results/kst/m1_old_files/` |
| `python3 kst_numbers/make_numbers.py results/kst out/numbers --commit-date 2026-12-20T15:45:12+07:00` | `numbers.tex` and `numbers.json` as in `results/kst_numbers/`; `check.txt` differs only in the line that names the folder |
| `(cd kst_numbers && python3 -m unittest test_make_numbers)` | `OK`; tests whose files are not part of this repository are skipped |

## Repeat the runs (PostgreSQL 16)

`kst_server.sh` starts a server of its own on port 5441, without a network connection. It expects
PostgreSQL 16 from Homebrew; for another installation, change `PGBIN` in the first lines. `KST_PGDATA` is
the data folder, a new one. Keep its path shorter than 90 characters, because the socket of the server
lies in it; with a longer path the server does not start. The folder grows to about 1 GB, and you can
delete it afterwards. In every new terminal, set `KST_PGDATA` and run the `eval` line again. Without the
first, the script uses `~/research_data/sqlrisk_kst/pg_official`, the folder of the recorded run; without
the second, the programs look for a server on port 5432. `kst_server.sh` and `oracle_kst.py` refuse this
port, because the server on it belongs to another study on our machine.

```bash
export KST_PGDATA="$HOME/sqlrisk_pgdata"
bash kst_server.sh start
eval "$(bash kst_server.sh env)"
python3 -m pytest tests -q
python3 oracle_kst.py cases --protocol delayed --cases p2,p7,p15,n1,n2,n4,n5,h1 --out out/m2_delayed_a
python3 oracle_kst.py cases --protocol normal --cases p2,p7,p15,n1,n2,n4,n5,h1 --out out/m2_normal_a
python3 oracle_kst.py cases --protocol delayed --cases p14,n3,n6 --out out/m2_delayed_b
python3 oracle_kst.py cases --protocol normal --cases p14,n3,n6 --out out/m2_normal_b
python3 oracle_kst.py counter-check --out out/m3a_counter
python3 oracle_kst.py tpcc-load --out out/m3_load
python3 oracle_kst.py tpcc-hold --out out/m3b_hold
python3 oracle_kst.py tpcc-pairs --pairs NEWORD/DELIVERY --out out/m3c_neword_delivery
python3 oracle_kst.py tpcc-pairs --pairs NEWORD/PAYMENT,DELIVERY/PAYMENT,PAYMENT/PAYMENT --out out/m3c_other_pairs
```

Run the commands one after the other, because they share one database. With the server, the tests end
with `149 passed`. Each run prints a line for every case or pair and writes the same counts to
`summary.json`; compare them with the folder of the same name in `results/kst/`. Expect deadlocks in p2,
p7, p14, p15 and h1 (h1 in about half of the delayed trials), and none in n1 to n6 and the HammerDB
pairs. The counts of the normal trials depend on timing and can differ much from the recorded ones.
`counter-check` should report `the counting method WORKS`, `tpcc-load` should report `data complete`, and
no call should wait in `tpcc-hold`. The commands take about a quarter of an hour; the recorded session
took 35 minutes with the pauses between them. An output folder that exists is refused, and so is a second
`tpcc-load` on the same server, because the data is already there.

The first runs (Table I) can be repeated on the same server. If you leave them out, run only the last two
lines of the next block; the first of them stops the server. `oracle_pg.py --force` replaces
`results/oracle_labels.csv`, which `scorer.py` and `proof_old_files.py` read, so work in a copy of the
repository. The program drops and creates the schema `o` in the database that it is given. It takes five
to eight minutes and should end with `confirmed=48/48`. A file of p7 can end without a deadlock in its
100 trials; the program then prints `False` for it and counts one less, which refutes nothing.

```bash
python3 oracle_pg.py --dsn "dbname=sqlrisk_kst" --force
bash kst_server.sh stop
unset PGHOST PGPORT PGUSER
```

## Use it on your own procedures

Put the tables, foreign keys and triggers into one file and the procedures into another, for example
`schema.sql` and `procs.sql`. Then list the pairs of calls to compare in a file `pairs.csv` in the same
folder:

```
case,kind,base,schema_file,proc_file,first,second,expected
two_courses,deadlock,,schema.sql,procs.sql,add_two,add_two,open
one_course,control,,schema.sql,procs.sql,add_course,add_course,open
```

`first` and `second` are the procedures that the two clients call. `kind` must be `deadlock`, `control`
or `tpcc` and only decides in which line of the summary the pair is counted. `base` may stay empty, and
`expected` may be any word, here `open` for not known; both are only copied to the output.

```bash
python3 ablation_kst.py /path/to/pairs.csv /path/to/out --repeats 1
```

The table on the screen shows the answer of each version: `warned`, `defer` (not decided) or `-` (nothing
found). Use the answer of `M`, the refined version. `kst_cases/manifest.csv` is a complete example with all
its files. The columns `cycles`, `swaps`, `deferred` and `not_read` of `ablation_kst.csv` give the reasons:
which procedure holds which lock and requests which other one, or which statement was not read.

The answer `-` does not mean that a pair is safe. The tool gives no message when a body calls a function
that writes (`PERFORM f()`, `x := f()`, `SELECT f()`), when two different procedures lock rows of one
table in opposite orders, when one statement locks several rows, or when a body writes through a view.
Section IV of the paper names the known limits. The part of the tool that reads the SQL files has these
in addition:

- Put every body between `$$`. If a body in another form (a tag such as `$body$`, single quotes, or
  `BEGIN ATOMIC`) stands before one with `$$`, the tool takes the text of the second procedure for that of
  the first and does not see the second. It gives no message unless the pair names the second procedure. No
  PostgreSQL file of this repository has such a body.
- Write table names in small letters, without a schema name and without double quotes (`course`, not
  `public.course`), and declare foreign keys inside `CREATE TABLE`. Otherwise version `I` does not connect
  the tables: for a foreign key, `ablation_kst.py` stops with a message; for a trigger, `I` misses the locks
  without a message. A file from `pg_dump` needs these changes and the option `--no-owner`: the tool does
  not read the `OWNER` lines, and `M` then answers `defer` instead of `-`.

## Preregistration and order of events

| Date (UTC+7) | Event |
|---|---|
| 13 August 2026 | preregistration committed in the authors' private repository; first test runs |
| 1 September 2026 | first amendment (how p14 is run) and the first runs, Table I |
| 20 December 2026, 15:45 | second amendment committed, here as `45151a9`, together with the new cases, the analyzer and the programs of the runs, before any of the new cases was measured |
| 21 December 2026, 12:31 to 13:06 | the measurements of the second amendment, one day earlier than planned |

`kst_numbers/make_numbers.py` was in the matching private commit `ecb02a1` (15:45:12, nine seconds earlier)
and was added here later, unchanged. The time given to it with `--commit-date` is that of this private commit.

The history of this repository was rewritten once, on 22 December 2026, before it became public. In every
commit, three comment lines of each p14 file changed: an invented personnel code was replaced by another
one that belongs to nobody, an example of such a code was taken out, and the explanation of such codes
now says less. Author and committer were given one name, the one on the paper. The dates, the messages
and all other lines are the original ones. The original history is kept in a private repository. The
commit of the second amendment was pushed there on 20 December 2026 at 15:45:23 (UTC+7), almost 21 hours
before the first measurement. A reader cannot check this time.

`PREREGISTRATION.md` is an English translation. It ends with the list of deviations.
`PREREGISTRATION_AMENDMENT_2.md` has not been changed since its commit. In both documents, "the lead author"
is Arun Reungsilpkolkarn, who approved the amendments and made all runs that the paper reports.

## Notes on the recorded results

- In `results/kst` and `results/kst_numbers/check.txt`, the path of the home folder is replaced by
  `<home>`. Two further things were changed there because of the personnel code named above: the same
  three comment lines in `p14_delayed.sql` and `p14_normal.sql` in `loaded_sql/`, and the hashes of the
  p14 case in `ablation_kst.json` and in the files `run.json`. The hashes belong to the file with the old
  comment lines, which is not published, and are left out. Nothing else was changed.
- Ten files that the run of 21 December used are not byte for byte the same here: `oracle_pg.py`,
  `kst_cases/base/p14_key_update_cascade.sql`, and the eight files
  `corpus_gen/p14_key_update_cascade__*.sql`, which `proof_old_files.py` read. In the program, two
  messages were translated from Thai. In each p14 file, four comment lines differ: in the first, the word
  "Thai-" was taken out; in the second, the explanation of the personnel codes now says less; in the
  third, a Thai word was translated and the personnel code replaced; in the fourth, an example of a code
  was taken out. `results/kst/CHANGED_LINES.diff` shows all of these lines, with the old code, the old
  explanation and the example masked. When it is undone
  (`patch -R -p1 < results/kst/CHANGED_LINES.diff`), `oracle_pg.py` has the hash that `run.json` records.
  The recorded files `p14_delayed.sql` and `p14_normal.sql` keep the Thai word (line 41); it means
  "degree".
- The personnel code in a comment of p14 (`B02002`) is invented.
- p14 rebuilds the personnel case with a declared cascade. In the original system, a Sybase ASE 15.0.3
  server, an update trigger rewrote the rows; "real-world scenario" in the header of the case does not mean
  the cascade. The header also explains the cycle that the analyzer reports, between `personnel` and
  `teaching_log`. The deadlock on the server is between two rows of `personnel` (line `ORACLE_NOTE`), so the
  paper counts p14 as found only at table level.
- The comparisons on toy pairs in section 9 of the second amendment were tests. Their files are not part of
  this repository, and the paper does not use them.
- Comments in the older programs and case files date from the submitted version. They use its table
  numbers and words, and some claim more than the final paper, for example that the treatment at table
  level is conservative (`ir/schema.py`), or that every cycle through added locks is a deadlock
  (`analyzers/implicit.py`). Where they differ, the paper holds. They were kept, so that the programs and
  cases stay those of the run of 21 December, apart from the lines named above. Some name texts that are
  not part of this repository (`TRIGGER_VIEW_FK_EXTENSION.md` in `ir/schema.py`), and where
  `compare_tools.py` names the README, see [`paper/SUBMITTED_VERSION.md`](paper/SUBMITTED_VERSION.md).

## License and files from other projects

Our own files are under the MIT License ([`LICENSE`](LICENSE)). Ten files come from HammerDB, pg_partman
and the Microsoft SQL Server samples and keep their own licenses. [`THIRD_PARTY.md`](THIRD_PARTY.md) lists
them with the notices.

TPC-C is a trademark of the Transaction Processing Performance Council. This repository reports no TPC
benchmark result.

## Use of generative AI

The authors used a generative AI system, Anthropic's Claude. It wrote parts of the analyzer and its
tests, of the analysis scripts, of the new cases, of the schema and data for the HammerDB pairs and of
the program that runs them, and it helped to review the code. It also drafted the second amendment, this
README and the other notes of this repository. Commits that were made with it carry the line
`Co-Authored-By: Claude`; in `643a46d` the line is missing. The acknowledgment of the paper states how it
was used for the paper. The authors take full responsibility for all content.
