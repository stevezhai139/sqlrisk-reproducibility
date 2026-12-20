"""Calls each TPC-C procedure alone, one client, one new connection per call, on a copy of the
loaded data: shows that the calls are written correctly and how long one call takes."""
import collections
import os
import random
import statistics
import sys
import time

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import oracle_kst as k  # noqa: E402

dsn = f"dbname={k.PREFIX}"
main = k.open_admin(dsn)
t0 = time.monotonic()
adm = k.fresh_copy(main, dsn)
print(f"fresh copy {time.monotonic() - t0:.2f} s")
for proc in ("NEWORD", "DELIVERY", "PAYMENT", "OSTAT", "SLEV"):
    rng, ms, states, first = random.Random(1), [], collections.Counter(), None
    for _ in range(200):
        calls, x = k.tpcc_pair(adm, proc, "DELIVERY", rng)
        if proc == "PAYMENT" and _ % 2:
            calls, x = k.tpcc_pair(adm, proc, proc, rng)
        conn = k.connect(dsn, k.RUN_DB)
        with conn.cursor() as c:
            c.execute("SELECT setseed(%s)", (k.seeds2(rng)[0],))
            t = time.monotonic()
            try:
                c.execute(calls[0][0])
                states["ok"] += 1
                first = first or (calls[0][0], str(c.fetchone())[:150] if c.description else None)
            except psycopg2.Error as e:
                states[f"{e.pgcode} {e.diag.constraint_name}"] += 1
            ms.append((time.monotonic() - t) * 1000)
        conn.close()
        if proc == "DELIVERY":
            assert k.scalar(adm, k.carrier_sql(x)), "the order was not delivered"
    print(f"{proc:9} median {statistics.median(ms):.1f} ms, min {min(ms):.1f}, max {max(ms):.1f}  {dict(states)}\n   {first}")
for q in ("SELECT count(*) FROM orders WHERE o_id > 3000", "SELECT count(*) FROM new_order",
          "SELECT count(*) FROM history", "SELECT sum(w_ytd) FROM warehouse"):
    print(q, "->", k.scalar(adm, q))
adm.close()
