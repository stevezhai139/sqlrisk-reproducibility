-- PROC: p9_touch_account_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: single audit trigger accounts -> audit_log, no return edge ->
--   triggering graph is acyclic. SAFE control for AP9.
CREATE TABLE accounts2 (id int PRIMARY KEY, balance int);
CREATE TABLE audit_log2 (id serial PRIMARY KEY, account_id int);

CREATE OR REPLACE FUNCTION log_only() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO audit_log2 (account_id) VALUES (1);
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_log2 AFTER UPDATE ON accounts2
  FOR EACH ROW EXECUTE FUNCTION log_only();

CREATE OR REPLACE PROCEDURE p9_touch_account_safe(aid int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE accounts2 SET balance = balance + 1 WHERE id = aid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
