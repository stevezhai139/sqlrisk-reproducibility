-- PROC: newt_p15_swap_course
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- ORACLE_ARGS: w0={odd}, 101, 102; w1={even}, 102, 101
-- ORACLE_SEED: INSERT INTO orca_sections (section_id, capacity, seats_taken) VALUES (101, 500, 0), (102, 500, 0) ON CONFLICT DO NOTHING
-- ORACLE_SEED: INSERT INTO kudu_enrollment (student_id, section_id) SELECT g, 101 FROM generate_series(1, 399, 2) g
-- ORACLE_SEED: INSERT INTO kudu_enrollment (student_id, section_id) SELECT g, 102 FROM generate_series(2, 400, 2) g
-- GROUND_TRUTH: registration Add/Drop with data-integrity triggers (real system:
--   seat counters maintained by AFTER INSERT/DELETE triggers on kudu_enrollment).
--   swap_course(student, drop_sec, add_sec): DELETE old kudu_enrollment (trigger
--   decrements orca_sections.seats_taken for drop_sec) then INSERT new (trigger
--   increments for add_sec). The proc thus acquires ROW locks on orca_sections
--   under TWO DISTINCT parameters in fixed order — invisible in its own SQL
--   (the orca_sections writes live in trigger bodies) AND invisible to table-level
--   wait-for graphs (single table). Two students swapping the same pair of
--   orca_sections (drop X add Y vs drop Y add X) = hold-and-wait loop -> 40P01;
--   under load the hot counter rows queue and the system degrades/crashes.
CREATE TABLE orca_sections (
  section_id int PRIMARY KEY,
  capacity int,
  seats_taken int
);
CREATE TABLE kudu_enrollment (
  id serial PRIMARY KEY,
  student_id int,
  section_id int REFERENCES orca_sections(section_id)
);

CREATE OR REPLACE FUNCTION toad_seat_inc() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE orca_sections SET seats_taken = seats_taken + 1 WHERE section_id = NEW.section_id;
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION fox_seat_dec() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE orca_sections SET seats_taken = seats_taken - 1 WHERE section_id = OLD.section_id;
  RETURN OLD;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER moth_trg_seat_inc AFTER INSERT ON kudu_enrollment
  FOR EACH ROW EXECUTE FUNCTION toad_seat_inc();
CREATE TRIGGER tern_trg_seat_dec AFTER DELETE ON kudu_enrollment
  FOR EACH ROW EXECUTE FUNCTION fox_seat_dec();

CREATE OR REPLACE PROCEDURE newt_p15_swap_course(sid int, drop_sec int, add_sec int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  DELETE FROM kudu_enrollment WHERE student_id = sid AND section_id = drop_sec;
  INSERT INTO kudu_enrollment (student_id, section_id) VALUES (sid, add_sec);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
