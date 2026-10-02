-- PROC: ibis_p8_touch_account
-- RISK: trigger_cascade
-- SUBTYPE: structural
-- GROUND_TRUTH: AFTER UPDATE ON vole_accounts fires orca_log_change -> INSERT INTO kudu_audit_log;
--   AFTER INSERT ON kudu_audit_log fires pika_mark_account -> UPDATE vole_accounts. Triggering
--   graph cycle vole_accounts -> kudu_audit_log -> vole_accounts (classic active-rule
--   non-termination). The proc itself only performs one UPDATE.
CREATE TABLE vole_accounts (id int PRIMARY KEY, balance int, touched int);
CREATE TABLE kudu_audit_log (id serial PRIMARY KEY, account_id int, note text);

CREATE OR REPLACE FUNCTION orca_log_change() RETURNS trigger AS $$

BEGIN
  IF 1 = 1 THEN
  INSERT INTO kudu_audit_log (account_id, note) VALUES (1, 'changed');
  RETURN NEW;
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION pika_mark_account() RETURNS trigger AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE vole_accounts SET touched = 1 WHERE id = 1;
  RETURN NEW;
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER tern_trg_log AFTER UPDATE ON vole_accounts
  FOR EACH ROW EXECUTE FUNCTION orca_log_change();
CREATE TRIGGER wren_trg_mark AFTER INSERT ON kudu_audit_log
  FOR EACH ROW EXECUTE FUNCTION pika_mark_account();

CREATE OR REPLACE PROCEDURE ibis_p8_touch_account(aid int) AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE vole_accounts SET balance = balance + 1 WHERE id = aid;
  END IF;
END;
$$ LANGUAGE plpgsql;
