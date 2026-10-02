-- PROC: p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop (FOR-IN-SELECT) issues a per-row query keyed by the
--   loop variable -> N+1.
CREATE OR REPLACE PROCEDURE p5_email_customers() AS $$
DECLARE
  r record;
  addr text;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  FOR r IN SELECT id FROM customers WHERE active = true LOOP
    SELECT email INTO addr FROM contact_info WHERE customer_id = r.id;
    INSERT INTO outbox (addr) VALUES (addr);
  END LOOP;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
