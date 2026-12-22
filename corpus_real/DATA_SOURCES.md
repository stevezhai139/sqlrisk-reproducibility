# corpus_real — third-party stored procedures (provenance ledger)

Rule: every file carries SOURCE / URL / LICENSE / RETRIEVED in its header and
`GROUND_TRUTH: unknown`. These files are exploratory: they have no constructed labels and never
enter the sanity gate. `scan_real.py` scans them, and `compare_tools.py` runs a linter on the five
HammerDB files. A copy of the five HammerDB procedures (`kst_cases/tpcc/hammerdb_procs.sql`) was
analyzed in pairs and loaded into a test database on 21 December 2026, and NEWORD, DELIVERY and
PAYMENT were run there.

## tpcc_pg/ — 5 procedures, retrieved 2026-09-01
HammerDB `pgoltp.tcl`: the TPC-C PostgreSQL stored procedures NEWORD, DELIVERY, PAYMENT, OSTAT
and SLEV. Licence GPL, version 3 or later (upstream); see `THIRD_PARTY.md`.
Chosen because they are genuine server-side procedures, concurrency-heavy by design
(multi-table writes, per-line loops), and widely known.

Scan (`results/real_scan_tpcc_pg.csv`):
- NEWORD and DELIVERY: deadlock (RISK) — a table-level wait-for cycle over `orders` and
  `new_order` in the written lock order (`scan_real.py` looks only for cycles of requested locks. It
  runs no swap check, so it does not show the warning about two calls of PAYMENT in Table IV of the
  final paper. These files carry no DDL, so no implicit edges are added). On 21 December 2026 the pair was run
  with the ten foreign keys of TPC-C declared (`kst_cases/tpcc/`): no deadlock in 500 trials in
  which the two calls overlapped (`results/kst/m3c_neword_delivery/`). Four of the five
  procedures (all but SLEV, and including the read-only OSTAT) ship with an exception handler
  for `serialization_failure OR deadlock_detected OR no_data_found`, so the handlers are not
  evidence of this particular cycle.
- NEWORD and PAYMENT: rbar (RISK) — false positives. No loop in either procedure contains DML
  (NEWORD's loops fill and sum arrays; PAYMENT's loop walks a cursor to the median customer by
  name). The rbar check in `analyzers/analyzers.py` collects `nx.descendants` of the loop
  header, and in this control-flow graph those include every statement after the loop. The
  defect was found after the run of record and is left in place so that the recorded results
  re-derive unchanged. The refined version (mode `M`) counts only the statements inside the loop.
- OSTAT: n_plus_1 (RISK) — false positive. The N+1 check is procedure-level (a row loop plus an
  equality-keyed query anywhere in the body); OSTAT's row loop issues no query.
- NEWORD, PAYMENT, OSTAT: non_termination (DEFER).
- SLEV: cartesian_blowup (DEFER) — a bare-column range join that cannot be attributed to tables.

What reading this code changed in the analyzer (regression tests in `tests/`):
- DML inside data-modifying CTEs was invisible to lock and write extraction;
- identifier case was not normalised (`ORDERS` versus `orders`);
- join bridges were counted only for qualified equijoins; a bridge is now any column-to-column
  comparison between attributed tables, and an unattributable join routes to DEFER
  (`tests/test_cartesian_bridges.py`, `tests/test_real_idioms.py`).

## pgpartman/ — 3 procedures, retrieved 2026-09-01
pg_partman `sql/procedures`: production partition maintenance. PostgreSQL License.
Preparation: `@extschema@` replaced by `partman`.

Scan (`results/real_scan_pgpartman.csv`): `run_maintenance_proc` = n_plus_1 (RISK), the right shape
for the wrong reason: the loop runs one `EXECUTE` per partition set by design, but that `EXECUTE` is
opaque to the analyzer, and the flag comes from the keyed-query heuristic matching
`undo_in_progress = false` in the loop's own driving query. `partition_data_proc` and
`undo_partition_proc` = non_termination (DEFER): each bare `LOOP` runs until a batch moves no rows
(unless the caller passes `p_loop_count`), a data-dependent bound; the analyzer defers every bare
`LOOP ... END LOOP` without inspecting its exit. Dynamic SQL is opaque
to lock extraction: an `EXECUTE` of an assembled string yields no lock targets. (Before
2026-10-08 these two were reported clean, because `/* ... */` comments were not stripped and an
`END IF;` inside a commented-out block ended the parsed body early; see `PREREGISTRATION.md`,
"Deviations", item 10.) `run_maintenance_proc` also takes a session-level advisory lock that is released only
on the normal exit path; no analyzer covers this yet.

## adventureworks_tsql/ — 2 procedures in one file, retrieved 2026-09-01
AdventureWorks OLTP install script (Microsoft `sql-server-samples`): `uspPrintError` and
`uspLogError`. MIT licence. T-SQL, static analysis only. The fetch returned the first 2,236
lines of the script, so larger procedures in the same file are not included.

Scan (`results/real_scan_adventureworks_tsql.csv`): both clean. Three T-SQL idioms found while
loading them are covered by `tests/test_tsql_real_idioms.py`.

The submitted version of the paper counted five extraction idioms: DML inside data-modifying CTEs
and identifier case (TPC-C), and bracketed identifiers, a parameter list before `AS`, and `INSERT`
without `INTO` (AdventureWorks). The join-bridge change is a change of definition, and the comment
handling of 8 October 2026 a defect fix (`PREREGISTRATION.md`, "Deviations", item 10).

Planned extensions, after a check of their licenses: the First Responder Kit `sp_Blitz` procedures,
`sp_whoisactive`, the larger AdventureWorks procedures, and license-filtered procedures mined from GitHub.
