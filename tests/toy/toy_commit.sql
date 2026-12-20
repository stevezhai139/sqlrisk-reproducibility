-- Toy procedures for the tests of oracle_kst.py. They are not cases of the study.
-- ORACLE_TX: autocommit
-- ORACLE_ARGS: w0={t}, 900; w1=900, {t}
CREATE TABLE box (id int PRIMARY KEY, n int);

CREATE OR REPLACE PROCEDURE toy_two(a int, b int) AS $$
BEGIN
  UPDATE box SET n = n + 1 WHERE id = a;
  COMMIT;
  UPDATE box SET n = n + 1 WHERE id = b;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE PROCEDURE toy_up(a int, b int) AS $$
BEGIN
  UPDATE box SET n = n + 1 WHERE id = least(a, b);
  UPDATE box SET n = n + 1 WHERE id = greatest(a, b);
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE PROCEDURE toy_quick(a int) AS $$
BEGIN
  UPDATE box SET n = n + 1 WHERE id = a;
  COMMIT;
END;
$$ LANGUAGE plpgsql;
-- ORACLE_SEED: INSERT INTO box SELECT g, 0 FROM generate_series(0, 1000) g ON CONFLICT DO NOTHING
