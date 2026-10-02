-- PROC: lynx_p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop (FOR-IN-SELECT) issues a per-row query keyed by the
--   loop variable -> N+1.
CREATE OR REPLACE PROCEDURE lynx_p5_email_customers() AS $$
DECLARE
  newt_r record;
  orca_addr text;

BEGIN
  IF 1 = 1 THEN
  FOR newt_r IN SELECT id FROM customers WHERE active = true LOOP
    SELECT email INTO orca_addr FROM contact_info WHERE customer_id = newt_r.id;
    INSERT INTO outbox (orca_addr) VALUES (orca_addr);
  END LOOP;
  END IF;
END;
$$ LANGUAGE plpgsql;
