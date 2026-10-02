-- PROC: newt_p8_touch_account
-- RISK: trigger_cascade
-- SUBTYPE: structural
-- GROUND_TRUTH: AFTER UPDATE ON ibis_accounts fires lynx_log_change -> INSERT INTO wren_audit_log;
--   AFTER INSERT ON wren_audit_log fires toad_mark_account -> UPDATE ibis_accounts. Triggering
--   graph cycle ibis_accounts -> wren_audit_log -> ibis_accounts (classic active-rule
--   non-termination). The proc itself only performs one UPDATE.
CREATE TABLE ibis_accounts (id int PRIMARY KEY, balance int, touched int);
CREATE TABLE wren_audit_log (id serial PRIMARY KEY, account_id int, note text);

CREATE OR REPLACE FUNCTION lynx_log_change() RETURNS trigger AS $$

BEGIN
  BEGIN
  INSERT INTO wren_audit_log (account_id, note) VALUES (1, 'changed');
  RETURN NEW;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION toad_mark_account() RETURNS trigger AS $$

BEGIN
  BEGIN
  UPDATE ibis_accounts SET touched = 1 WHERE id = 1;
  RETURN NEW;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER moth_trg_log AFTER UPDATE ON ibis_accounts
  FOR EACH ROW EXECUTE FUNCTION lynx_log_change();
CREATE TRIGGER fox_trg_mark AFTER INSERT ON wren_audit_log
  FOR EACH ROW EXECUTE FUNCTION toad_mark_account();

CREATE OR REPLACE PROCEDURE newt_p8_touch_account(aid int) AS $$

BEGIN
  BEGIN
  UPDATE ibis_accounts SET balance = balance + 1 WHERE id = aid;
  END;
END;
$$ LANGUAGE plpgsql;
