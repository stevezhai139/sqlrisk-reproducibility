# corpus_real — third-party stored procedures (provenance ledger)

Rule: every file carries SOURCE / URL / LICENSE / RETRIEVED in its header and
`GROUND_TRUTH: unknown`. These files are exploratory: they have no constructed labels, are
scanned only through `scan_real.py`, and never enter the sanity gate or the oracle.

## tpcc_pg/ — 5 procedures, retrieved 2026-09-01
HammerDB `pgoltp.tcl`: the TPC-C PostgreSQL stored procedures NEWORD, DELIVERY, PAYMENT, OSTAT
and SLEV. Licence GPL-3.0 (upstream); kept for attribution and used for analysis only.
Chosen because they are genuine server-side procedures, concurrency-heavy by design
(`FOR UPDATE`, per-line loops), and widely known.

Scan (`results/real_scan_tpcc_pg.csv`):
- NEWORD and DELIVERY: deadlock (RISK) — a wait-for cycle over `orders` and `new_order`.
  Four of the five procedures (all but SLEV) ship with an exception handler for
  `serialization_failure OR deadlock_detected OR no_data_found`.
- NEWORD and PAYMENT: rbar (RISK) — loops that implement what the TPC-C specification
  prescribes (the per-line loop; the cursor walk to the median customer by name).
- OSTAT: n_plus_1 (RISK). NEWORD, PAYMENT, OSTAT: non_termination (DEFER).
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

Scan (`results/real_scan_pgpartman.csv`): `run_maintenance_proc` = n_plus_1 (RISK), a loop that
issues `EXECUTE` per row by design; `partition_data_proc` and `undo_partition_proc` are reported
clean because they assemble their statements as strings — dynamic SQL is opaque to this
analysis. `run_maintenance_proc` also takes a session-level advisory lock that is released only
on the normal exit path; no analyzer covers this yet.

## adventureworks_tsql/ — 2 procedures in one file, retrieved 2026-09-01
AdventureWorks OLTP install script (Microsoft `sql-server-samples`): `uspPrintError` and
`uspLogError`. MIT licence. T-SQL, static analysis only. The fetch returned the first 2,236
lines of the script, so larger procedures in the same file are not included.

Scan (`results/real_scan_adventureworks_tsql.csv`): both clean. Three T-SQL idioms found while
loading them are covered by `tests/test_tsql_real_idioms.py`.
