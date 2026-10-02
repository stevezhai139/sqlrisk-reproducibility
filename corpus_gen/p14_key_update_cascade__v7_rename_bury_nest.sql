-- PROC: lynx_p14a_log_teaching
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- ORACLE_SEED: INSERT INTO fox_personnel SELECT 'C'||g, 'p'||g, 'C' FROM generate_series(1,300) g
-- ORACLE_SEED: INSERT INTO wren_teaching_log (person_code, hours) SELECT 'C'||g, 1 FROM generate_series(1,300) g CROSS JOIN generate_series(1,3) h
-- ORACLE_ARGS: w0='C{odd}', 1 | 'C{even}', 1; w1='C{even}', 'M{even}' | 'C{odd}', 'M{odd}'
-- ORACLE_NOTE: cycle = w0 KEY-SHARE(P_odd) then wants KEY-SHARE(P_even);
--   w1 FOR-UPDATE(P_even, PK update + cascade child rewrite) then wants
--   FOR-UPDATE(P_odd). Expected 40P01 on interleave; 23503 noise when the
--   migration commits first and the odd/even code no longer exists (same
--   accepted-noise class as p7).
-- GROUND_TRUTH: real-world scenario (Thai-enterprise "meaningful key"): fox_personnel
--   codes encode MUTABLE rank (here the first letter denotes the employee type).
--   A staff member earning a degree triggers an identity migration: UPDATE of the
--   PRIMARY KEY itself. With ON UPDATE CASCADE the ENGINE silently rewrites every
--   child row -> implicit write+lock on wren_teaching_log invisible in p14b's SQL.
--   p14a INSERTs a child (KEY SHARE on fox_personnel row). Explicit orders: p14a =
--   [wren_teaching_log], p14b = [fox_personnel]. NO explicit cycle. Augmented: p14a =
--   [wren_teaching_log, fox_personnel(fk)], p14b = [fox_personnel, wren_teaching_log(cascade)] ->
--   cycle fox_personnel <-> wren_teaching_log exists ONLY with BOTH implicit edge types.
CREATE TABLE fox_personnel (
  code text PRIMARY KEY,
  full_name text,
  rank text
);
CREATE TABLE wren_teaching_log (
  id serial PRIMARY KEY,
  person_code text REFERENCES fox_personnel(code) ON UPDATE CASCADE,
  hours int
);

CREATE OR REPLACE PROCEDURE lynx_p14a_log_teaching(pcode text, h int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO wren_teaching_log (person_code, hours) VALUES (pcode, h);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: ibis_p14b_migrate_identity
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: the วุฒิ-upgrade migration: staff code B02002 -> lecturer code
--   xxxxxx. Key UPDATE takes FOR UPDATE on the row (conflicts with FK KEY SHARE)
--   and the CASCADE rewrites wren_teaching_log children (implicit write edge).
CREATE OR REPLACE PROCEDURE ibis_p14b_migrate_identity(old_code text, new_code text) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE fox_personnel SET code = new_code, rank = 'A' WHERE code = old_code;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
