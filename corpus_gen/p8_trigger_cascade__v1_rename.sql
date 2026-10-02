-- PROC: toad_p8_touch_account
-- RISK: trigger_cascade
-- SUBTYPE: structural
-- GROUND_TRUTH: AFTER UPDATE ON tern_accounts fires ibis_log_change -> INSERT INTO vole_audit_log;
--   AFTER INSERT ON vole_audit_log fires wren_mark_account -> UPDATE tern_accounts. Triggering
--   graph cycle tern_accounts -> vole_audit_log -> tern_accounts (classic active-rule
--   non-termination). The proc itself only performs one UPDATE.
CREATE TABLE tern_accounts (id int PRIMARY KEY, balance int, touched int);
CREATE TABLE vole_audit_log (id serial PRIMARY KEY, account_id int, note text);

CREATE OR REPLACE FUNCTION ibis_log_change() RETURNS trigger AS $$
BEGIN
  INSERT INTO vole_audit_log (account_id, note) VALUES (1, 'changed');
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION wren_mark_account() RETURNS trigger AS $$
BEGIN
  UPDATE tern_accounts SET touched = 1 WHERE id = 1;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER fox_trg_log AFTER UPDATE ON tern_accounts
  FOR EACH ROW EXECUTE FUNCTION ibis_log_change();
CREATE TRIGGER moth_trg_mark AFTER INSERT ON vole_audit_log
  FOR EACH ROW EXECUTE FUNCTION wren_mark_account();

CREATE OR REPLACE PROCEDURE toad_p8_touch_account(aid int) AS $$
BEGIN
  UPDATE tern_accounts SET balance = balance + 1 WHERE id = aid;
END;
$$ LANGUAGE plpgsql;
