#!/usr/bin/env python3
"""pg_lock_facts.py — compare the row locks of mode M with those of a live
PostgreSQL 16, on toy statements only (no registered case).

Usage: python3 -B tests/pg_lock_facts.py "host=SOCKETDIR port=PORT dbname=postgres"
One session runs the statement and keeps its transaction open; a second one
reads the modes with the extension pgrowlocks. New rows are not visible to the
second session, so mode INS is left out of the comparison.
"""
import os
import sys
import tempfile

import psycopg2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from analyzers.modes import expand                              # noqa: E402
from frontend import frontend_pg                                # noqa: E402
from frontend.lock_ops import LockSchema, statement_ops          # noqa: E402

DDL = """
CREATE TABLE member (mid int PRIMARY KEY, card text UNIQUE, points int, mail text);
CREATE UNIQUE INDEX part ON member (points) WHERE points > 1000;
CREATE UNIQUE INDEX expr ON member (lower(mail));
CREATE TABLE room (rid int PRIMARY KEY, seats int);
CREATE TABLE loan (lid int PRIMARY KEY, mid int REFERENCES member(mid), days int);
CREATE TABLE badge (bno int, card text REFERENCES member(card) ON UPDATE CASCADE ON DELETE SET NULL, colour text);
CREATE TABLE pass (card text PRIMARY KEY REFERENCES member(card) ON UPDATE CASCADE ON DELETE CASCADE);
CREATE TABLE visit (vno int PRIMARY KEY, rid int REFERENCES room(rid) ON DELETE CASCADE, note text);
CREATE TABLE tally (tno int PRIMARY KEY, n int);
CREATE FUNCTION tally_fn() RETURNS trigger AS $$
BEGIN
  UPDATE tally SET n = n + 1 WHERE tno = 1;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER t1 AFTER UPDATE OF note ON visit FOR EACH ROW EXECUTE FUNCTION tally_fn();
CREATE TRIGGER t2 AFTER INSERT ON loan FOR EACH ROW EXECUTE FUNCTION tally_fn();
CREATE TABLE fixed (fid int PRIMARY KEY, v int);
CREATE FUNCTION fixed_fn() RETURNS trigger AS $$
BEGIN
  NEW.fid := NEW.fid + 100;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER t3 BEFORE UPDATE ON fixed FOR EACH ROW EXECUTE FUNCTION fixed_fn();
"""
DATA = """
INSERT INTO member VALUES (1, 'a', 1, 'x'), (2, 'b', 2, 'y'), (3, 'c', 3, 'z');
INSERT INTO room VALUES (1, 10), (2, 10);
INSERT INTO loan VALUES (1, 1, 5);
INSERT INTO badge VALUES (1, 'b', 'red');
INSERT INTO pass VALUES ('b');
INSERT INTO visit VALUES (1, 1, 'n');
INSERT INTO tally VALUES (1, 0);
INSERT INTO fixed VALUES (1, 0);
"""
STATEMENTS = [
    "UPDATE member SET points = 5 WHERE mid = 1",
    "UPDATE member SET points = 5000 WHERE mid = 1",
    "UPDATE member SET mail = 'new' WHERE mid = 1",
    "UPDATE member SET mid = mid, points = 9 WHERE mid = 1",
    "UPDATE member SET card = card WHERE mid = 2",
    "UPDATE member SET card = 'zz' WHERE mid = 2",
    "UPDATE member SET mid = 77 WHERE mid = 3",
    "DELETE FROM member WHERE mid = 2",
    "INSERT INTO loan VALUES (2, 2, 5)",
    "UPDATE loan SET mid = 2 WHERE lid = 1",
    "UPDATE loan SET days = 6 WHERE lid = 1",
    "UPDATE loan SET mid = mid, days = 6 WHERE lid = 1",
    "DELETE FROM loan WHERE lid = 1",
    "INSERT INTO loan VALUES (1, 2, 5) ON CONFLICT (lid) DO UPDATE SET days = 8",
    "UPDATE visit SET note = 'm' WHERE vno = 1",
    "UPDATE visit SET note = note WHERE vno = 1",
    "UPDATE visit SET vno = 9 WHERE vno = 1",
    "DELETE FROM room WHERE rid = 1",
    "UPDATE room SET seats = 1 WHERE rid = 1",
    "UPDATE fixed SET v = 1 WHERE fid = 1",
    "SELECT 1 FROM member WHERE mid = 1 FOR UPDATE",
    "SELECT 1 FROM member WHERE mid = 1 FOR NO KEY UPDATE",
    "SELECT 1 FROM member WHERE mid = 1 FOR SHARE",
    "SELECT 1 FROM member WHERE mid = 1 FOR KEY SHARE",
    "SELECT 1 FROM loan l JOIN member m ON m.mid = l.mid WHERE l.lid = 1 FOR UPDATE OF l",
    "SELECT 1 FROM loan l JOIN member m ON m.mid = l.mid WHERE l.lid = 1 FOR SHARE",
    "WITH d AS (DELETE FROM visit WHERE vno = 1 RETURNING rid) UPDATE room SET seats = 0 FROM d WHERE room.rid = d.rid",
]
NAMES = {"For Key Share": "KS", "For Share": "SH", "For No Key Update": "NKU", "No Key Update": "NKU",
         "For Update": "FU", "Update": "FU"}
TABLES = ["member", "room", "loan", "badge", "pass", "visit", "tally", "fixed"]
STRENGTH = ["KS", "SH", "NKU", "FU"]


def strongest(pairs):
    best = {}
    for t, m in pairs:
        if t not in best or STRENGTH.index(m) > STRENGTH.index(best[t]):
            best[t] = m
    return best


def main(dsn):
    a, b = psycopg2.connect(dsn), psycopg2.connect(dsn)
    b.autocommit = True
    cur, look = a.cursor(), b.cursor()
    look.execute("SHOW server_version")
    print("PostgreSQL", look.fetchone()[0])
    look.execute("CREATE EXTENSION IF NOT EXISTS pgrowlocks")
    look.execute(DDL + DATA)
    with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as fh:
        fh.write(DDL)
    schema = LockSchema(DDL, frontend_pg.load_file(fh.name, True))
    os.unlink(fh.name)
    bad = 0
    for s in STATEMENTS:
        cur.execute(s)
        live = []
        for t in TABLES:
            look.execute("SELECT unnest(modes) FROM pgrowlocks(%s)", (t,))
            live += [(t, NAMES[m]) for (m,) in look.fetchall()]
        a.rollback()
        ops, _ = statement_ops(s, schema)
        locks = [x for op in ops for x in expand(op, schema) if x[1] != "INS"]
        sure = strongest((t, m) for t, m, _, note in locks if not note)
        noted = strongest((t, m) for t, m, _, note in locks)
        live = strongest(live)
        missing = {t: m for t, m in live.items() if noted.get(t) != m}
        extra = {t: m for t, m in sure.items() if live.get(t) != m}
        # ON CONFLICT takes one of two ways; M keeps the locks of both
        ok = not missing and (not extra or "ON CONFLICT" in s)
        bad += not ok
        print("DIFF " if not ok else "more " if extra else "same ", s, "| live", live, "| M sure", sure,
              "| M noted only", {t: m for t, m in noted.items() if sure.get(t) != m})
    print(f"{len(STATEMENTS) - bad} of {len(STATEMENTS)} statements agree")
    cur.execute("""DO $$ BEGIN
      UPDATE room SET seats = 0 WHERE rid = 1;
      BEGIN
        UPDATE tally SET n = 5 WHERE tno = 1;
        PERFORM 1 / 0;
      EXCEPTION WHEN others THEN NULL;
      END; END $$""")
    held = []
    for t in ("room", "tally"):
        look.execute("SELECT count(*) FROM pgrowlocks(%s)", (t,))
        held.append(look.fetchone()[0])
    a.rollback()
    print("after a handler: lock from before the block kept", held[0] == 1, "| lock of the block given back", held[1] == 0)
    bad += held != [1, 0]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
