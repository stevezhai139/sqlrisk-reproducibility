-- PROC: tern_p15_swap_course
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- ORACLE_ARGS: w0={odd}, 101, 102; w1={even}, 102, 101
-- ORACLE_SEED: INSERT INTO kudu_sections (section_id, capacity, seats_taken) VALUES (101, 500, 0), (102, 500, 0) ON CONFLICT DO NOTHING
-- ORACLE_SEED: INSERT INTO lynx_enrollment (student_id, section_id) SELECT g, 101 FROM generate_series(1, 399, 2) g
-- ORACLE_SEED: INSERT INTO lynx_enrollment (student_id, section_id) SELECT g, 102 FROM generate_series(2, 400, 2) g
-- GROUND_TRUTH: registration Add/Drop with data-integrity triggers (real system:
--   seat counters maintained by AFTER INSERT/DELETE triggers on lynx_enrollment).
--   swap_course(student, drop_sec, add_sec): DELETE old lynx_enrollment (trigger
--   decrements kudu_sections.seats_taken for drop_sec) then INSERT new (trigger
--   increments for add_sec). The proc thus acquires ROW locks on kudu_sections
--   under TWO DISTINCT parameters in fixed order — invisible in its own SQL
--   (the kudu_sections writes live in trigger bodies) AND invisible to table-level
--   wait-for graphs (single table). Two students swapping the same pair of
--   kudu_sections (drop X add Y vs drop Y add X) = hold-and-wait loop -> 40P01;
--   under load the hot counter rows queue and the system degrades/crashes.
CREATE TABLE kudu_sections (
  section_id int PRIMARY KEY,
  capacity int,
  seats_taken int
);
CREATE TABLE lynx_enrollment (
  id serial PRIMARY KEY,
  student_id int,
  section_id int REFERENCES kudu_sections(section_id)
);

CREATE OR REPLACE FUNCTION vole_seat_inc() RETURNS trigger AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE kudu_sections SET seats_taken = seats_taken + 1 WHERE section_id = NEW.section_id;
  RETURN NEW;
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION pika_seat_dec() RETURNS trigger AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE kudu_sections SET seats_taken = seats_taken - 1 WHERE section_id = OLD.section_id;
  RETURN OLD;
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER newt_trg_seat_inc AFTER INSERT ON lynx_enrollment
  FOR EACH ROW EXECUTE FUNCTION vole_seat_inc();
CREATE TRIGGER fox_trg_seat_dec AFTER DELETE ON lynx_enrollment
  FOR EACH ROW EXECUTE FUNCTION pika_seat_dec();

CREATE OR REPLACE PROCEDURE tern_p15_swap_course(sid int, drop_sec int, add_sec int) AS $$

BEGIN
  IF 1 = 1 THEN
  DELETE FROM lynx_enrollment WHERE student_id = sid AND section_id = drop_sec;
  INSERT INTO lynx_enrollment (student_id, section_id) VALUES (sid, add_sec);
  END IF;
END;
$$ LANGUAGE plpgsql;
