"""Loads every registered case file, plain and with the pauses, and calls ONE procedure alone with
one client. This shows only that the files run; two clients never meet here."""
import os
import shutil
import sys
import tempfile

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import oracle_kst as k  # noqa: E402

CASES = os.path.join(k.HERE, "kst_cases")
admin = k.open_admin(f"dbname={k.PREFIX}")
tmp = tempfile.mkdtemp()
bad = 0
for cid, case in k.manifest(CASES).items():
    if case["kind"] == "tpcc":
        continue
    for pause in (0.0, k.PAUSE):
        for side in (0, 1):
            run = type("R", (), {"out": tmp})
            path, seeds, args, tx = k.prepare(run, CASES, case, pause, False, f"{pause}")
            sigs = k.load(admin, path, seeds)          # a fresh schema before every single call
            for t in (0, 99):
                conn = psycopg2.connect(f"dbname={k.PREFIX} options='-c search_path=o'")
                conn.autocommit = not tx
                out = []
                try:
                    with conn.cursor() as c:
                        for call in k.calls_of(case, sigs, args, t)[side]:
                            c.execute(call)
                            out.append("ok")
                    if tx:
                        conn.commit()
                except psycopg2.Error as e:
                    out.append(f"{e.pgcode} {e.diag.message_primary}")
                conn.close()
                ok = all(x == "ok" for x in out) or (cid in ("p7", "n3") and side == 1 and "23503" in out[-1])
                bad += not ok
                print(f"{'ok ' if ok else 'BAD'} {cid:3} pause={pause} side={side} t={t} "
                      f"{'transaction' if tx else 'autocommit'} {k.calls_of(case, sigs, args, t)[side]} {out}")
shutil.rmtree(tmp)
sys.exit(bad)
