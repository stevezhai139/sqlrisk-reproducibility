-- PROC: p8_touch_account
-- RISK: trigger_cascade
-- SUBTYPE: structural
-- GROUND_TRUTH: AFTER UPDATE ON accounts fires log_change -> INSERT INTO audit_log;
--   AFTER INSERT ON audit_log fires mark_account -> UPDATE accounts. Triggering
--   graph cycle accounts -> audit_log -> accounts (classic active-rule
--   non-termination). The proc itself only performs one UPDATE.
CREATE TABLE accounts (id int PRIMARY KEY, balance int, touched int);
CREATE TABLE audit_log (id serial PRIMARY KEY, account_id int, note text);

CREATE OR REPLACE FUNCTION log_change() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO audit_log (account_id, note) VALUES (1, 'changed');
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mark_account() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE accounts SET touched = 1 WHERE id = 1;
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_log AFTER UPDATE ON accounts
  FOR EACH ROW EXECUTE FUNCTION log_change();
CREATE TRIGGER trg_mark AFTER INSERT ON audit_log
  FOR EACH ROW EXECUTE FUNCTION mark_account();

CREATE OR REPLACE PROCEDURE p8_touch_account(aid int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE accounts SET balance = balance + 1 WHERE id = aid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
