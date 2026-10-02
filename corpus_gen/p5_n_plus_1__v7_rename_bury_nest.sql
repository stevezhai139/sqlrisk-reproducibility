-- PROC: tern_p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop (FOR-IN-SELECT) issues a per-row query keyed by the
--   loop variable -> N+1.
CREATE OR REPLACE PROCEDURE tern_p5_email_customers() AS $$
DECLARE
  vole_r record;
  kudu_addr text;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  FOR vole_r IN SELECT id FROM customers WHERE active = true LOOP
    SELECT email INTO kudu_addr FROM contact_info WHERE customer_id = vole_r.id;
    INSERT INTO outbox (kudu_addr) VALUES (kudu_addr);
  END LOOP;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
