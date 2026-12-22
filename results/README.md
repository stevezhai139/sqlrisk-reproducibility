# The recorded results

## Runs of 1 September 2026 and earlier

| File | Content |
|---|---|
| `corpus_manifest.csv` | the 120 generated files: base case, risk, rewriting steps, seed |
| `detections.csv` | the answer of the extended version (mode `I`) for each of the 176 expected results. `SEM_OK`: the expected answer was DEFER (p4). `extra`: further warnings on the same procedure, which the count leaves out; there are 16, all `rbar`, on p4 and p5, whose loops write rows one by one |
| `benchmark.csv` | the same, counted for each risk and rewriting |
| `oracle_labels.csv` | the run on PostgreSQL: 48 files, the last of three runs that were committed on 1 September 2026 (`../PREREGISTRATION.md`, deviation 14). `hits` is the number of trials with a deadlock (SQLSTATE 40P01) among `trials`; `observed` holds the error codes of the clients, for example 23503 for a foreign-key error and 54001 for a stack overflow |
| `oracle_v1_shakedown.log`, `..2.log`, `..3.log` | the three test runs of 13 August 2026, before the run of record. In the first, nothing was confirmed, because the set-up and some case files still had errors (for example 42P01, a table that was not found). In the second, p7 did not deadlock, because its first version changed the customer without changing the key (in the file committed at 13:22 that day: `UPDATE customers SET credit = credit + 5 WHERE id = cid;`, the same statement as in n2); the case was then changed to a DELETE. The third confirmed the new form |
| `real_scan_tpcc_pg.csv`, `real_scan_pgpartman.csv`, `real_scan_adventureworks_tsql.csv` | the findings on ten procedures of other projects, without a schema. That of HammerDB is the last of three scans of 1 September 2026 (deviation 14). The scan of pg_partman was recorded again on 8 October 2026 after a correction of the reader (`../PREREGISTRATION.md`, deviation 10) |
| `tool_compare.csv` | the findings of SQLFluff 4.3.0, recorded again on 27 October 2026 (deviation 11); not in the final paper |

## Run of 21 December 2026: `kst/`

Every folder was written by one command and never changed, except for the path of the home folder and,
for p14, three comment lines about personnel codes and the hashes of the file (`../README.md`, "Notes on
the recorded results").

| Folder | Measurement of the second amendment |
|---|---|
| `m1_modes` | 1: the answers of the three versions on 11 cases and 15 HammerDB pairs, and the analysis time |
| `m1_old_files` | 1: the three versions on the 120 old files; `compare.txt` lists every difference from `detections.csv` |
| `m2_delayed_a`, `m2_delayed_b` | 2: 100 delayed trials for each case |
| `m2_normal_a`, `m2_normal_b` | 2: 500 normal trials for each case |
| `m3a_counter` | 3a: test of the counting method with p2 |
| `m3_load` | the TPC-C data: rows of each table, number of foreign keys |
| `m3b_hold` | 3b: NEWORD keeps its locks while DELIVERY runs, and the reverse |
| `m3c_neword_delivery`, `m3c_other_pairs` | 3c: 500 valid trials for each HammerDB pair with a warning |
| `CHANGED_LINES.diff` | added later: the lines in which ten files differ from those of the run (`../README.md`, "Notes on the recorded results") |
| `server.log` | the log of the server for the whole session. It begins with the tests that ran before the first measurement (deadlocks of toy procedures such as `toy_two`) |

A folder of a live run holds `run.json` (command, start, end, seed, versions, all server settings, load
of the machine, hashes of the programs and cases), `trials.csv` (one line for each trial), `summary.json`
(the counts; `unexpected` is the number of trials that are not valid, for the HammerDB pairs mostly
trials in which the two calls overlapped for less than 0.2 ms) and, for the cases, `loaded_sql/` (the
procedures as they were loaded, with the pauses of the delayed trials).

### Columns of `trials.csv`

| Column | Meaning |
|---|---|
| `case`, `protocol` | the case or pair; `delayed`, `normal`, `handler` (3a), `hold` (3a, 3b) or `pairs` (3c) |
| `block`, `trial` | number of the freshly built schema or data; number of the trial |
| `first`, `second`, `call0`, `call1` | the procedures of client 0 and client 1, and their calls. Two calls of one transaction are separated by a vertical bar |
| `delay0_ms`, `delay1_ms` | the random start delays |
| `setseed0`, `setseed1` | the seeds for random numbers inside the server (3b and 3c) |
| `wall_start`, `pid0`, `pid1` | start of the trial, process numbers in the server |
| `start0_ms`, `end0_ms`, `start1_ms`, `end1_ms` | start and end of each client, counted from the start of the trial |
| `overlap_ms` | the time during which both clients were active; negative if they did not meet |
| `state0`, `state1` | `ok`, or the SQLSTATE of the error: 40P01 deadlock, 23503 foreign key, 55P03 lock timeout in the hold trials; `not_run` if the call was not made |
| `returned0`, `returned1`, `message0`, `message1` | the values that the call returned; message, detail and context of an error |
| `deadlocks_before`, `deadlocks_after` | the deadlock counter of the server |
| `hit_client`, `hit_counter`, `hit` | a client saw 40P01; the counter rose; at least one of the two |
| `valid` | the trial counts, by the rule of section 5 of the second amendment |
| `note` | for HammerDB: the warehouse (`w`), district (`d`) and customer (`c`) on which the two calls meet, the order, and whether DELIVERY delivered it (`delivered` in 3c, `probe` in 3b). In PAYMENT/PAYMENT they are those of the customer; one call pays in warehouse 1 and the other in warehouse 2. In 3b `waited` says whether the second call had to wait |

The rows of the `hold` tests leave the columns of the block, the start delays, the overlap, the counter and
the hits empty; those of 3a leave `valid` empty too. `m3_load/trials.csv` has other columns: one line for each table, with its number of rows.

### Columns of `m1_modes/ablation_kst.csv`

One line for each case or pair and version (`mode`). `warned` is the warning that the paper counts;
`deferred_only` marks an answer that is only DEFER. `cycles` and `swaps` give the locks behind a warning,
`deferred` the reasons for a DEFER; if a statement could not be read, the reason stands in `not_read`.
`swaps_of_one_procedure` lists findings about two calls of one procedure when the pair has two different
ones; they do not count for the pair. `not_read` names statements that the tool could not read.
`columns_unknown` names updates whose changed columns it could not tell; for these it assumes the strongest
lock mode. `foreign_keys` and `triggers` are the numbers that it read. `time_ms_all` holds the 20
measured times and `time_ms_median` their median. `ablation_kst.json` holds the same with the hashes of
all inputs and of the code.

## `kst_numbers/`

`numbers.tex`, `numbers.json` and `check.txt`, computed from `kst/` by `../kst_numbers/make_numbers.py`.
