-- PROC: moth_p9_touch_account_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: single audit trigger accounts -> audit_log, no return edge ->
--   triggering graph is acyclic. SAFE control for AP9.
CREATE TABLE lynx_accounts2 (id int PRIMARY KEY, balance int);
CREATE TABLE vole_audit_log2 (id serial PRIMARY KEY, account_id int);

CREATE OR REPLACE FUNCTION fox_log_only() RETURNS trigger AS $$

BEGIN
  BEGIN
  INSERT INTO vole_audit_log2 (account_id) VALUES (1);
  RETURN NEW;
  END;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER ibis_trg_log2 AFTER UPDATE ON lynx_accounts2
  FOR EACH ROW EXECUTE FUNCTION fox_log_only();

CREATE OR REPLACE PROCEDURE moth_p9_touch_account_safe(aid int) AS $$

BEGIN
  BEGIN
  UPDATE lynx_accounts2 SET balance = balance + 1 WHERE id = aid;
  END;
END;
$$ LANGUAGE plpgsql;
