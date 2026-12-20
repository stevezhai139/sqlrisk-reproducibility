# Amendment 2 of the preregistration: near-miss controls, TPC-C with foreign keys, and the comparison of three modes

- **Paper:** KST 2027 #1571381299 (sqlrisk), accepted on 19 December 2026 with major revision
- **Approved by the lead author:** 20 December 2026, 15:40 (UTC+7)
- **Committed before the first measurement:** in the commit that adds this file; the history of the repository gives its time
- **Official run:** planned for 22 December 2026, by the lead author, on the lead author's Mac (PostgreSQL 16.9), one command at a time


## 1. Reason

Reviewer 2 asked how often the deadlock check warns wrongly, what the locks added by the engine contribute, and what the tool reports on TPC-C when the foreign keys are declared. The comparison with and without these locks was preregistered on 13 August 2026 and was not carried out (deviation 5). The title, the problem, the method and the benchmark of 15 base cases stay as they are.

**No new case (h1, n1 to n6, TPC-C with foreign keys) was measured before the commit named above.** For the old cases p2, p7, p14 and p15 the verdicts of E, I and M are already known from the test on the 120 old files on 20 December: E misses p7, p14 and p15, while I and M find all four. Section 9 lists everything that was known or run earlier.

## 2. Words

- **Pair:** two calls that run at the same time; in p14 and n6, two transactions of two calls each. **Trial:** one such run.
- **Warning:** the analyzer answers RISK for the pair. Mode M can also answer DEFER, which means "not decided". A DEFER is listed separately in every table and is never counted as a warning or left out.
- **Base case:** one of the four old cases that deadlocked on PostgreSQL. **Control:** a pair made from a base case by one change, after which no deadlock should be possible.
- **Delayed trial:** 0.05 s pause after every statement of a procedure except the last one and except a COMMIT, after which no lock is held. If a client makes several calls in one transaction (p14, n6), the pause stands between the calls.
- **Normal trial:** the procedures are not changed and nothing is paused.
- **Overlap:** the time during which both clients are active in a trial.

## 3. The three modes

| Mode | What it counts |
|---|---|
| **E** | only the locks that the statements request, and the swap check without a schema |
| **I** | the version that was submitted: E and the locks that the engine adds (foreign keys, cascades, triggers). Every result on the old files must stay the same |
| **M** | I with the rules of Appendix A; 576 lines of new code, including the report of the three modes, and 76 lines added to old files |

**What a warning of M means.** A transaction is one call of a procedure, or the part of a call between two COMMIT or ROLLBACK statements. A reported cycle is a ring of at least two concurrent transactions, possibly calls of the same procedure. Each holds a row lock and then requests one that, by PostgreSQL's conflict table, must wait for the lock that the next one holds. A lock counts only if that kind of statement takes it, directly or through one foreign key, cascade or trigger, and only on a path without COMMIT or ROLLBACK; a newly inserted row counts as locked. The report certifies this order for tables and lock modes. Whether they meet on the same rows depends on arguments and data.

**New rows.** M counts a newly inserted row as locked, but not against the check of a foreign key with NO ACTION or RESTRICT. Because of this exception we expect no warning on n1. The exception is true in PostgreSQL: the check does not see a row that another transaction has not committed. The same is true for cascades, but there M does not apply it, because then M would not report p14. A pair like n1 with ON DELETE CASCADE therefore gets a warning although it cannot deadlock.

**DEFER.** M answers DEFER, always with the reason, in the ten situations that Appendix A lists, for example when an order of locks needs the second pass of a loop, or when M does not read a statement.

**The silent misses that we know of:** one statement that locks several rows in an order that is not fixed; a function that writes and is called inside an expression; two different procedures that lock two rows of one table in opposite orders; a variable that changes between two statements; two branches of one procedure that lock rows in opposite orders when at least one row is given by a constant; two rows computed from the same name, such as p and 3 - p; a write through a view. The first one occurs in NEWORD (section 5). The last three do not occur in the cases of section 4.

M also has no rule for rows that are locked in a fixed order, so we expect a false warning on n4.

**M is not a blind test:** its authors knew the controls.

## 4. Cases

Files: `kst_cases/`, listed in `kst_cases/manifest.csv`.

| Case | Made from | The one change | Why no deadlock should happen |
|---|---|---|---|
| p2, p7, p14, p15 | old base files, byte for byte | none | they deadlock (recorded on 1 September 2026) |
| **h1** | p2 | the first procedure starts with an update of ledger and a COMMIT | it can deadlock, in its second transaction |
| **n1** | p7 | the second procedure deletes the customer first and updates the inventory second | both procedures lock the two rows in the same order |
| **n2** | p7 | the second procedure changes the credit of the customer instead of deleting the customer | FOR KEY SHARE and FOR NO KEY UPDATE do not conflict |
| **n3** | p7 | the first procedure changes the quantity of an order instead of inserting one | the foreign key keeps its value, so the customer row is not locked |
| **n4** | p15 | the procedure first locks both sections in ascending order | every call takes the two rows in the same order |
| **n5** | p2 | a COMMIT between the two updates of the first procedure | this procedure never holds one row while it waits for the other |
| **n6** | p14 | the second procedure changes the rank and keeps the code | no cascade runs, and the two lock modes do not conflict |

**n1** uses a customer without orders in every trial, because the delete would otherwise fail before it asks for the second lock. The code differs from p7 only in the order of the two statements.

**p14 and n6:** each client makes two calls in one transaction. One call of each p14 procedure cannot deadlock, because the cascade does not see the new row of the other transaction. The real deadlock arises when the two clients lock two rows of personnel in opposite orders. I and M read one call per transaction and report p14 through a different cycle, between the tables personnel and teaching_log, which does not happen at run time. **We count p14 as found at table level, and the paper says this openly.**

**TPC-C:** the five HammerDB procedures, unchanged, as 15 pairs (10 of two different procedures, 5 of a procedure with itself). HammerDB's script for PostgreSQL declares no foreign key. The schema is therefore ours: HammerDB's table names with the ten foreign keys of TPC-C 5.11, clause 1.3, without any ON DELETE or ON UPDATE action. The data have **two warehouses**, because two PAYMENT calls in one warehouse meet at the warehouse row, where the second call waits before it holds any lock. Such trials could not show anything.

## 5. Measurements

**Measurement 1. What E, I and M report** on the 11 cases and the 15 pairs (`ablation_kst.py`, no database). The script stops if a procedure or a foreign key is not read. It also records the analysis time of each pair and mode, 20 repetitions, reported as the median. Mode M is also run over the 120 old files with the scorer, so that the detection table of the paper can be given for M.

**Measurement 2. Controls and base cases on PostgreSQL.** For each of the 11 cases 100 delayed and 500 normal trials, all by the same method (`oracle_kst.py cases`). The schema is rebuilt every 100 trials. Start delays are 0 to 20 ms, as in the earlier runs. n5 and h1 run without an outer transaction, because PostgreSQL does not allow COMMIT inside one.

**Measurement 3. TPC-C pairs on PostgreSQL.**

- **3a. Check of the counting method.** Four of the five HammerDB procedures catch the deadlock error themselves, so the client never sees it. We therefore read the counter of the server (`pg_stat_database.deadlocks`), in a new transaction and only after both server processes have left `pg_stat_activity`. The check runs p2 with HammerDB's exception handler, 100 delayed trials. Then p2 runs ten times with one client holding its locks, where the second client must wait each time.
- **3b. Hold test for NEWORD and DELIVERY.** One procedure runs in an open transaction and keeps all its locks. Then the other runs with `lock_timeout = 1s`, and both roll back. 100 valid trials in each direction. NEWORD gets the customer whose order DELIVERY delivers next. All 20 districts are used, and after every 20 trials the next orders. Error 55P03 means that the second call had to wait.
- **3c. Pairs that overlap.** Every pair that gets a warning in any mode is run, also if it is not one of the four predicted pairs. Each call is its own transaction. Both calls get the same district and customer (with DELIVERY, the customer whose order is delivered next). Two PAYMENT calls pay in different warehouses for the same customer. Start delays are 0 to 1 ms, because one call alone took 1 to 3 ms (median) when we tested the loader. Each pair starts from a fresh copy of the data, renewed after every 500 trials. A pair that gets only a DEFER is listed and not run.

**What 3c cannot show.** Pairs without a warning are not run, so this measurement cannot show missed deadlocks on TPC-C. We know of one possible miss: two NEWORD calls of different districts can lock stock rows in opposite orders inside one UPDATE. No mode models this. 500 trials would not test it: in our runs an order has 5 to 15 items, and the procedure draws each at random from 100,000. Even two orders of 15 items share two or more stock rows with a probability of only about 2 in a million (calculated, not measured).

**A deadlock (hit)** is error 40P01 at a client or a rise of the server's counter during the trial.

**Valid trial.** Measurement 2: no error except 40P01 and, for p7, p14, n1 and n3, the foreign-key error 23503, which is expected there. An overlap is not required; the runner counts the trials with an overlap of at least 0.2 ms, and **this number stands beside every 0 of 500**. Measurement 3c: the two calls overlap by at least 0.2 ms and neither ends with an error other than 40P01. TPC-C itself asks for an unused item in 1% of the NEWORD calls, and these fail with 23503. Measurement 3b: the first call ends without error, and the second ends without error or with 55P03. A hit counts even if the trial is not valid.

Every trial writes its raw values: calls with parameters, times, SQLSTATE and messages, process numbers, and the counter before and after. Every run writes the server version, all server settings, the md5 of the code and the cases, the start time and the load of the machine. Existing results are never overwritten. The server is a new one that is used only for this study (port 5441, default settings, `log_lock_waits = on`). Seed 20261220 fixes the arguments and the delays; the interleaving of the two clients cannot be repeated.

## 6. Number of trials

N = ⌈ln α / ln(1 − p)⌉ as in the paper. With p = 0.01 and α = 0.01, N = 459.

- **Normal trials and TPC-C pairs: 500.** A pair that deadlocks in 1% of the runs or more is missed with probability below 1% (0.99^500 = 0.0066). The value of p is lower than in the paper (0.05), because two confirmed variants of p7 deadlocked in only 2 of 100 trials.
- **What this bound means for the cases:** it holds for runs that start with a random delay of 0 to 20 ms, as ours do, not for runs that overlap. Many normal trials never meet: in two test runs with toy pairs only 34 and 62 of 500 trials overlapped by at least 0.2 ms. The evidence for trials that do meet comes from the delayed protocol.
- **Delayed trials: 100.** In the base cases the pause makes both clients hold their first lock when they ask for the second. The control counts as tested only if its base case deadlocks in at least 50 of 100 trials by the same method.
- **TPC-C pairs** continue until 500 valid trials, which all overlap, with at most 1,500 trials in all.
- **Hold test:** 100 valid trials in each direction; it stops after 150 tries per direction.

No run stops early and no run is extended because of what it shows.

## 7. Hypotheses, predicted numbers and decision rules

All numbers in this section are predictions from reading the code and the PostgreSQL manual, except the twelve cells marked †. These are known from the test on the 120 old files (section 9, item 5).

**H1, warnings.**

| Pair | E | I | M |
|---|---|---|---|
| p2 | warning † | warning † | warning † |
| p7, p14, p15 | - † | warning † | warning † |
| h1 | - | - | warning |
| n1 | - | - | - |
| n2, n3, n6 | - | warning | - |
| n4 | - | warning | warning |
| n5 | warning | warning | - |
| NEWORD/DELIVERY | warning | warning | warning |
| NEWORD/PAYMENT, DELIVERY/PAYMENT | - | warning | - |
| PAYMENT/PAYMENT | warning | warning | - |
| the other 11 TPC-C pairs | - | - | - |
| **Deadlock cases found, of 5** | **1** | **4** | **5** |
| **Controls with a warning, of 6** | **1** | **5** | **1** |
| **TPC-C pairs with a warning, of 15** | **2** | **4** | **1** |

H1 is false if any cell differs, but the cells marked † cannot support it. Every difference is reported. p14 counts as found at table level (section 4). We make no prediction about DEFER answers of M.

**H2, live runs of the cases.** No control deadlocks. Each base case deadlocks in at least 50 of 100 delayed trials (we expect nearly all) and in at least one of 500 normal trials. h1 deadlocks at least once in the delayed trials (we expect about half, because the order of the start decides).

**H3, live runs of TPC-C.** The counter rises in at least 50 of 100 trials of 3a while the client sees no 40P01, and the second client waits in 10 of 10. No call waits in the 200 hold trials. No pair deadlocks in 500 valid trials.

| Result | What we write |
|---|---|
| A mode warns on more controls than predicted | the number and the reason for each control; the sentence about the mode is made weaker |
| E also finds p7, p14, p15 or h1 | the added locks are less necessary than we claimed; contribution (ii) is reduced by these cases |
| M misses a confirmed deadlock, or answers only DEFER on it | it stands in the table, and M is not called an improvement without this exception |
| A control deadlocks once, in any trial | our explanation of its locks was wrong; the case is relabelled as a deadlock case, the explanation is corrected, and a warning on it is no longer called false |
| A base case stays below 50 of 100 delayed trials | the pause becomes 0.2 s, once, for this base case and its controls; if it stays below 50, these controls are reported as "not tested" in delayed trials |
| h1 never deadlocks | h1 leaves the count, four confirmed deadlocks remain, and this is said |
| A base case shows no deadlock in normal trials | reported; the zero of its controls in normal trials then says little, and this is said |
| Fewer than 459 valid trials | the number is reported with the rate that it can exclude, 1 − 0.01^(1/n) |
| Fewer than 100 valid trials in a delayed run or in one direction of the hold test | the number is reported, and the pair is called "not fully tested" |
| The check 3a fails | stop; no number of TPC-C deadlocks is reported, also not a zero |
| A call waits in the hold test | reported with the table and the tuple address from the error message, which trials.csv keeps; the sentence "the two cannot wait for each other" is dropped; 3c decides |
| A TPC-C pair deadlocks once | the warning on this pair was right; the count and the rows are reported. If the cycle has only locks that the statements request, we do not claim a deadlock through added locks |
| No TPC-C pair deadlocks | the warnings are reported as false alarms for these procedures and these trials, with the bound of section 6 |

A warning that E gives and I loses, or the reverse, is reported for each pair and never only as a total. No p-value is computed. The preregistered McNemar test is dropped, because the variants of one base case are not independent, and on the base cases only three pairs are predicted to differ between E and I.

## 8. What we never write, whatever the result

- "TPC-C has no deadlocks"; the trials cover the pairs, the arguments and the data above. Also not that the pairs without a warning are free of deadlocks.
- A false-alarm rate in percent. We chose the controls to provoke the tool, and TPC-C pairs are run only because they got a warning.
- A total of controls and TPC-C pairs.
- That sqlrisk finds deadlocks through added locks in real procedures.
- "Outperforms Grechanik et al." or "no other tool does this".
- That M was tested blind.
- "0 of 500" for a case without the number of trials that overlapped.

## 9. Known or run before this amendment

The independent readings and checks named in this amendment were made by separate sessions of a generative AI system that had not written the part they checked. The paper discloses the use of generative AI.

1. **A case like n2 was run by accident on 13 August 2026.** The first version of p7 changed the customer without changing the key. It gave **0 deadlocks in 600 trials** (six variants, 100 trials each), and the analyzer of that day warned on it. p7 was then changed to a DELETE. The result of n2 is therefore not a surprise.
2. The results of p2, p7, p14 and p15 of 1 September 2026 (base files: 9, 6, 8 and 6 deadlocks in 100 trials).
3. The scan of the five HammerDB procedures without foreign keys, reported in the submitted paper.
4. All predictions of section 7 were derived by two separate readings of the code and checked by a third.
5. **On 20 December 2026, before the approval:** each case file was loaded, and its procedures were called one at a time by one client. The TPC-C schema was read alone to count its ten foreign keys, the data were loaded, and each of the five procedures was called alone 200 times. The runner was tested with toy procedures. The analyzer was tested in the modes E, I and M on small files written for that purpose and on the 120 old files with their 176 labels, which include p2, p7, p14 and p15. Result: I gives the published results; E misses all labels of p7, p14 and p15 (40 labels); M gives the same outcome as I on all 176 labels. The detection table for M is therefore known as well. An independent check compared M with PostgreSQL on 1,900 random toy pairs: 147 deadlocked, and M gave a warning on 127, DEFER on 17 and no answer on 3. These three were lock upgrades; DEFER reason 9 (Appendix A) and the reading of ELSEIF were added after this check. After these changes M was compared on 3,300 toy pairs: 1,400 from the first check, including the three silent ones, and 1,900 new. Of these 3,300, 344 deadlocked; M warned on 243, gave DEFER on 101 and was silent on none. A second independent check followed. It found no silent miss on 171 further deadlocks of random toy pairs, and three patterns, written by hand, that M misses without a sign (the last three in the list of section 3).
6. **Rehearsal on 20 December 2026, before the approval:** the planned commands were tried with two switches that show no result. With `oracle_kst.py --serial` the second client starts only after the first one has left the server, so no two calls overlap and no deadlock is possible. With `ablation_kst.py --check-only` the files are read and no pair is analysed. All commands of measurements 2 and 3 worked, with fewer trials than in section 5. Measurement 1 was tried only up to the reading of its files, and all 26 rows of the manifest were read completely. **The analyzer gave no answer on h1, n1 to n6 or TPC-C with foreign keys. On that day no two clients ran a registered case at the same time, and for h1, n1 to n6 and TPC-C with foreign keys this has never been done.**

**Between the commit and the official run,** the runner may be tried with the toy procedures and p2, and with everything else only through these two switches. Outputs of such tries are kept, marked as tests and not reported.

## 10. Order, cutting rule and cut-off

1. Measurement 1 with the analysis time and the 120 old files in mode M
2. Measurement 2 for p2, p7, p15, n1, n2, n4, n5 and h1; then for p14, n3 and n6
3. Measurement 3a; then 3b and 3c for NEWORD/DELIVERY
4. Measurement 3c for the other TPC-C pairs with a warning

If time runs out, we cut from the end. **A part that was not run is reported as not run.**

**Cut-off for M:** Tuesday 22 December 2026, 12:00 (UTC+7). M counts as verified if its tests pass, the results of mode I on the 120 old files equal the published ones, an independent check has no open error, and it is committed. Otherwise only E and I are reported, and the paper says that they warn on controls and miss h1, with the measured numbers. The live runs do not wait for M. We plan to commit M together with this amendment, before the first live run. If it is committed later, the paper says so and names the live results that existed then. If M is not committed when they start, measurement 1 waits until M is committed or until 12:00, and 3c follows measurement 1, which names its pairs.

## 11. Deviations that are allowed

1. A defect stops a script or makes its output wrong: we correct it, record the commit, repeat the whole command and keep the old output. An answer of E, I or M that differs from section 7, or that the live runs contradict, is a result and not a defect. It is reported and never corrected.
2. The single longer pause of section 7.
3. The cutting rule and the cut-off of section 10.

After the first official run nothing else changes: not the cases, the counts, the definition of a hit, or the modes E and I. The only exception is M, which may be committed until 12:00, provided that no mode has yet been run on h1, n1 to n6 or TPC-C with foreign keys. After that, M is frozen.

## Appendix A. The rules of mode M

| Question | Rule of M |
|---|---|
| Which lock does a statement take? | DELETE takes FOR UPDATE. UPDATE takes FOR UPDATE if it changes a column of a unique index that a foreign key can use, otherwise FOR NO KEY UPDATE. If the columns or the table are unknown, M assumes FOR UPDATE |
| Which locks does the engine add? | FOR KEY SHARE on the parent row, only when a child row is inserted or its foreign key changes. Cascades and triggers count only for the events for which they are declared |
| When do two locks conflict? | only where Table 13.3 of the PostgreSQL 16 manual says so |
| What about a row that was just inserted? | it conflicts with every lock on its table, with two exceptions: (a) two INSERTs into a table without a unique index, (b) the check of a foreign key with NO ACTION or RESTRICT |
| Which locks are held together? | those on one path through the procedure. COMMIT and ROLLBACK end the path. The branches of an IF are alternatives; ELSEIF is read like ELSIF, and the condition of an ELSIF is read too. EXIT, CONTINUE and exception handlers are followed |
| What if a table is locked twice? | the second request counts if it is stronger, or if some path reaches it without the first |
| How does the swap check compare rows? | by the names in WHERE and VALUES only; equal names mean the same row. It speaks about two calls of one procedure and gives no warning for a pair of two different procedures |
| Row-by-row check (not a deadlock check) | counts only the statements inside the loop (`analyzers/analyzers.py`) |

**M answers DEFER**, with the reason, when a cycle exists only with one of the points 1 to 8, and always for 9 and 10:

1. a lock that a trigger or cascade causes one level further on
2. SET NULL or SET DEFAULT changes the child rows
3. the check of NO ACTION or RESTRICT reads the child rows
4. the table was locked before in the same transaction, at least as strongly
5. the order needs a second pass of a loop
6. a BEFORE trigger may write before the row itself is locked
7. the order of the parts of one WITH statement is not fixed
8. two locks on one table whose rows M cannot compare, or of which at least one comes from INSERT, SELECT ... FOR, a foreign key or a cascade
9. lock upgrade: both calls hold a lock on one table, and both then request a stronger one on it that the lock of the other blocks
10. a statement or a table definition that M does not read, for example dynamic SQL, CALL or MERGE
