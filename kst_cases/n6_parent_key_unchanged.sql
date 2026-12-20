-- PROC: n6a_log_teaching
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p14 (corpus_pg/xobj/p14_key_update_cascade.sql)
-- ORACLE_SEED: INSERT INTO personnel SELECT 'C'||g, 'p'||g, 'C' FROM generate_series(1,300) g
-- ORACLE_SEED: INSERT INTO teaching_log (person_code, hours) SELECT 'C'||g, 1 FROM generate_series(1,300) g CROSS JOIN generate_series(1,3) h
-- ORACLE_ARGS: w0='C{odd}', 1 | 'C{even}', 1; w1='C{even}', 'M{even}' | 'C{odd}', 'M{odd}'
-- DIFFERENCE: the second procedure changes only the rank and keeps the code; the key does not change, so no cascade runs, and FOR NO KEY UPDATE does not conflict with the FOR KEY SHARE of the foreign-key check, so neither call ever waits.
CREATE TABLE personnel (
  code text PRIMARY KEY,
  full_name text,
  rank text
);
CREATE TABLE teaching_log (
  id serial PRIMARY KEY,
  person_code text REFERENCES personnel(code) ON UPDATE CASCADE,
  hours int
);

CREATE OR REPLACE PROCEDURE n6a_log_teaching(pcode text, h int) AS $$
BEGIN
  INSERT INTO teaching_log (person_code, hours) VALUES (pcode, h);
END;
$$ LANGUAGE plpgsql;

-- PROC: n6b_change_rank
-- RISK: none
-- SUBTYPE: near_miss
CREATE OR REPLACE PROCEDURE n6b_change_rank(old_code text, new_code text) AS $$
BEGIN
  UPDATE personnel SET rank = 'A' WHERE code = old_code;
END;
$$ LANGUAGE plpgsql;
