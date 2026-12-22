# Files from other projects

The MIT license in `LICENSE` covers the files that the authors wrote. The ten files below come from
other projects and keep their own licenses. Each file names its source, address, license and the date
it was retrieved in its first lines. They are kept so that the analysis and the runs can be
repeated. The analyzer reads them as text, and the runs also load the five HammerDB procedures into a test
database.

| Files | Project | License |
|---|---|---|
| `corpus_real/tpcc_pg/neword.sql`, `payment.sql`, `delivery.sql`, `ostat.sql`, `slev.sql`; `kst_cases/tpcc/hammerdb_procs.sql` | HammerDB, `src/postgresql/pgoltp.tcl` (TPC-Council/HammerDB) | GPL, version 3 or later; notice below, full text in `LICENSES/GPL-3.0.txt` |
| `corpus_real/pgpartman/partition_data_proc.sql`, `run_maintenance_proc.sql`, `undo_partition_proc.sql` | pg_partman, `sql/procedures` (pgpartman/pg_partman) | PostgreSQL License; notice below |
| `corpus_real/adventureworks_tsql/usp_error_pair.sql` | Microsoft SQL Server samples, AdventureWorks install script (microsoft/sql-server-samples) | MIT; notice below |

## HammerDB

Copyright (C) HammerDB Ltd. Hosted by the TPC-Council.

HammerDB is free software: you can redistribute it and modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option)
any later version. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; see
sections 15 and 16 of `LICENSES/GPL-3.0.txt`. The notice stands in the file `hammerdb` of
https://github.com/TPC-Council/HammerDB at the commit named below (read on 22 December 2026).

The procedures were retrieved on 1 September 2026. They are copied without a change from
`src/postgresql/pgoltp.tcl`, lines 478 to 1006, at commit `4d401b1fa5690be28a070b663865b1f8164b4b1f` of
3 August 2026, the newest version of that file on that day. We compared the text with the original on
22 December 2026, character by character. Only the comment lines at the top of each procedure are ours. The
words "analysis-only use" in them describe our first use of the files. They restrict nobody: you may use,
change and pass on these procedures under the GPL. The comment lines stay as they are, because `run.json`
records the hash of the file.

`kst_cases/tpcc/load.sql` and `kst_cases/tpcc/schema_fk.sql` are our own work, but three things in the
schema follow HammerDB: the names of the tables and columns, the fact that `ol_delivery_d`, `ol_amount`,
`ol_dist_info` and `o_carrier_id` may be NULL (here most other columns may be NULL too), and the last two
lines, the unique indexes `customer_i2` and `orders_i2`.

Some recorded results quote statements of these procedures: `results/kst/m1_modes/ablation_kst.json`,
`results/kst/server.log`, and the error messages in `trials.csv` of `m3b_hold`, `m3c_neword_delivery` and
`m3c_other_pairs`. These quotations stay under the GPL. The error handler that `oracle_kst.py` adds to p2
for measurement 3a (`HANDLER`, three lines) has the text of HammerDB's handler; it also stands in
`results/kst/m3a_counter/loaded_sql/p2_handler.sql`.

## TPC-C specification

The tables and foreign keys of `kst_cases/tpcc/schema_fk.sql` follow clause 1.3, and the numbers of rows in
`load.sql` follow clause 4.3.3, of the TPC Benchmark C Standard Specification, revision 5.11, of the
Transaction Processing Performance Council.

## pg_partman

The procedures were retrieved on 1 September 2026. We replaced the placeholder `@extschema@` by `partman` and
added the comment lines at the top. This notice was read from
https://raw.githubusercontent.com/pgpartman/pg_partman/master/LICENSE.txt on 21 December 2026:

PG Partition Manager (pg_partman) is released under the PostgreSQL License, a liberal Open Source license, similar to the BSD or MIT licenses.

Copyright (c) 2017 OmniTI, Inc.
Copyright (c) 2018-2024 Crunchy Data Solutions, Inc.

Permission to use, copy, modify, and distribute this software and its documentation for any purpose, without fee, and without a written agreement is hereby granted, provided that the above copyright notice and this paragraph and the following two paragraphs appear in all copies.

IN NO EVENT SHALL THE AUTHOR BE LIABLE TO ANY PARTY FOR DIRECT, INDIRECT, SPECIAL, INCIDENTAL, OR CONSEQUENTIAL DAMAGES, INCLUDING LOST PROFITS, ARISING OUT OF THE USE OF THIS SOFTWARE AND ITS DOCUMENTATION, EVEN IF THE AUTHOR HAS BEEN ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

THE AUTHOR SPECIFICALLY DISCLAIMS ANY WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE. THE SOFTWARE PROVIDED HEREUNDER IS ON AN "AS IS" BASIS, AND THE AUTHOR HAS NO OBLIGATIONS TO PROVIDE MAINTENANCE, SUPPORT, UPDATES, ENHANCEMENTS, OR MODIFICATIONS.

## Microsoft SQL Server samples

The file holds two procedures of the install script, retrieved on 1 September 2026, with our comment lines at
the top. This notice was read from
https://raw.githubusercontent.com/microsoft/sql-server-samples/master/license.txt on 21 December 2026:

Microsoft SQL Server Sample Code

Copyright (c) Microsoft Corporation

All rights reserved.

MIT License.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
