-- PROC: moth_p8_touch_account
-- RISK: trigger_cascade
-- SUBTYPE: structural
-- GROUND_TRUTH: AFTER UPDATE ON vole_accounts fires ibis_log_change -> INSERT INTO tern_audit_log;
--   AFTER INSERT ON tern_audit_log fires toad_mark_account -> UPDATE vole_accounts. Triggering
--   graph cycle vole_accounts -> tern_audit_log -> vole_accounts (classic active-rule
--   non-termination). The proc itself only performs one UPDATE.
CREATE TABLE vole_accounts (id int PRIMARY KEY, balance int, touched int);
CREATE TABLE tern_audit_log (id serial PRIMARY KEY, account_id int, note text);

CREATE OR REPLACE FUNCTION ibis_log_change() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO tern_audit_log (account_id, note) VALUES (1, 'changed');
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION toad_mark_account() RETURNS trigger AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE vole_accounts SET touched = 1 WHERE id = 1;
  RETURN NEW;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER lynx_trg_log AFTER UPDATE ON vole_accounts
  FOR EACH ROW EXECUTE FUNCTION ibis_log_change();
CREATE TRIGGER newt_trg_mark AFTER INSERT ON tern_audit_log
  FOR EACH ROW EXECUTE FUNCTION toad_mark_account();

CREATE OR REPLACE PROCEDURE moth_p8_touch_account(aid int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE vole_accounts SET balance = balance + 1 WHERE id = aid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
