-- PROC: wren_p9_touch_account_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: single audit trigger accounts -> audit_log, no return edge ->
--   triggering graph is acyclic. SAFE control for AP9.
CREATE TABLE vole_accounts2 (id int PRIMARY KEY, balance int);
CREATE TABLE lynx_audit_log2 (id serial PRIMARY KEY, account_id int);

CREATE OR REPLACE FUNCTION orca_log_only() RETURNS trigger AS $$

BEGIN
  IF 1 = 1 THEN
  INSERT INTO lynx_audit_log2 (account_id) VALUES (1);
  RETURN NEW;
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER toad_trg_log2 AFTER UPDATE ON vole_accounts2
  FOR EACH ROW EXECUTE FUNCTION orca_log_only();

CREATE OR REPLACE PROCEDURE wren_p9_touch_account_safe(aid int) AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE vole_accounts2 SET balance = balance + 1 WHERE id = aid;
  END IF;
END;
$$ LANGUAGE plpgsql;
