-- PROC: n4_swap_course
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p15 (corpus_pg/xobj/p15_adddrop_trigger_deadlock.sql)
-- ORACLE_ARGS: w0={odd}, 101, 102; w1={even}, 102, 101
-- ORACLE_SEED: INSERT INTO sections (section_id, capacity, seats_taken) VALUES (101, 500, 0), (102, 500, 0) ON CONFLICT DO NOTHING
-- ORACLE_SEED: INSERT INTO enrollment (student_id, section_id) SELECT g, 101 FROM generate_series(1, 399, 2) g
-- ORACLE_SEED: INSERT INTO enrollment (student_id, section_id) SELECT g, 102 FROM generate_series(2, 400, 2) g
-- DIFFERENCE: one statement is added in front, which locks both section rows in ascending order of section_id; every call takes the two rows in this order, so a call that holds the second row already has the first.
CREATE TABLE sections (
  section_id int PRIMARY KEY,
  capacity int,
  seats_taken int
);
CREATE TABLE enrollment (
  id serial PRIMARY KEY,
  student_id int,
  section_id int REFERENCES sections(section_id)
);

CREATE OR REPLACE FUNCTION seat_inc() RETURNS trigger AS $$
BEGIN
  UPDATE sections SET seats_taken = seats_taken + 1 WHERE section_id = NEW.section_id;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION seat_dec() RETURNS trigger AS $$
BEGIN
  UPDATE sections SET seats_taken = seats_taken - 1 WHERE section_id = OLD.section_id;
  RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_seat_inc AFTER INSERT ON enrollment
  FOR EACH ROW EXECUTE FUNCTION seat_inc();
CREATE TRIGGER trg_seat_dec AFTER DELETE ON enrollment
  FOR EACH ROW EXECUTE FUNCTION seat_dec();

CREATE OR REPLACE PROCEDURE n4_swap_course(sid int, drop_sec int, add_sec int) AS $$
BEGIN
  PERFORM 1 FROM sections WHERE section_id IN (drop_sec, add_sec) ORDER BY section_id FOR UPDATE;
  PERFORM pg_sleep(0.05);
  DELETE FROM enrollment WHERE student_id = sid AND section_id = drop_sec;
  PERFORM pg_sleep(0.05);
  INSERT INTO enrollment (student_id, section_id) VALUES (sid, add_sec);
END;
$$ LANGUAGE plpgsql;
