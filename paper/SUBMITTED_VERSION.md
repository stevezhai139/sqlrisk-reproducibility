# Tables and figure of the submitted version

The version of the paper that was submitted for review had four tables and a figure that the final paper no
longer has. `generated/` keeps them, because the programs that made them and some comments still use their
numbers.

| Submitted version | File | Made by | From |
|---|---|---|---|
| Table 1, detections per category | `generated/tab_benchmark.tex` | `make_paper_tables.py` | `results/benchmark.csv` |
| Table 2, runs on PostgreSQL | `generated/tab_oracle.tex` | `make_paper_tables.py` | `results/oracle_labels.csv` |
| Table 3, scan of the HammerDB procedures | `generated/tab_tpcc.tex` | `make_paper_tables.py` | `results/real_scan_tpcc_pg.csv` |
| Table 4, a linter on the same files | `generated/tab_compare.tex` | `compare_tools.py` | `results/tool_compare.csv` |
| Fig. 2, deadlocks per case | `generated/fig_oracle_hits.pdf` | `make_paper_figs.py` | `results/oracle_labels.csv` |

Run in the root folder of the repository, `python3 make_paper_tables.py`, `python3 compare_tools.py` and
`python3 make_paper_figs.py` write them again. `compare_tools.py` also writes `results/tool_compare.csv`
again. The PDF of the figure differs only in its creation date.

The final paper gives the ranges of Table 2 in its Table I and the findings of Table 3 in Section VI. It
does not count the detections per category, because the analyzer had to give the expected answer on every
file before anything was counted. It compares no tools by a run.

## The linter in detail (Table 4 of the submitted version)

`compare_tools.py` runs SQLFluff 4.3.0 (`dialect=postgres`, default configuration) over the 120 generated
files and the five HammerDB procedures.

- The postgres dialect of SQLFluff parses each dollar-quoted body as a single string literal, so no
  statement inside a body is checked. Its rules see only the statements outside the bodies.
- *Risk-class flags* count files with a finding from a rule that aims at one of our risks. By our mapping
  these are AM08 and CV12, which flag an explicit `JOIN` without an `ON` or `USING` clause; neither
  inspects comma-separated `FROM` lists, the form that our cases use. Reviewed and left out: PG01 and PG02
  (how long DDL holds locks, not lock-order cycles; off by default), ST05 (subqueries in `FROM` or `JOIN`),
  ST11 (unused join), CV09 (blocked words, empty by default).
- *Non-layout flags* count files with any finding outside the layout (`LT`) family.
- The base file of p2, `corpus_gen/p2_deadlock_order__base.sql`, passes without a finding.
- SQLCheck and TSQLLint were compared by their documented rules, and for one rule of TSQLLint by its
  source:
  - The rules of SQLCheck contain no family about concurrency or procedures. Its check for nested
    subqueries fires on any nested `SELECT`, correlated or not, and so covers our correlated subquery.
  - TSQLLint has no rule about lock orders or deadlocks. Its rules for DELETE and UPDATE without `WHERE`
    match our case p10, its rule against cursors flags every cursor, closed or not, and its rule about join
    keywords flags every comma join. That last rule is not in the list in TSQLLint's README; it is defined
    in `source/TSQLLint.Infrastructure/Rules/JoinKeywordRule.cs`.
