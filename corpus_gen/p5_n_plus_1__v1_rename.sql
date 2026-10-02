-- PROC: ibis_p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop (FOR-IN-SELECT) issues a per-row query keyed by the
--   loop variable -> N+1.
CREATE OR REPLACE PROCEDURE ibis_p5_email_customers() AS $$
DECLARE
  lynx_r record;
  vole_addr text;
BEGIN
  FOR lynx_r IN SELECT id FROM customers WHERE active = true LOOP
    SELECT email INTO vole_addr FROM contact_info WHERE customer_id = lynx_r.id;
    INSERT INTO outbox (vole_addr) VALUES (vole_addr);
  END LOOP;
END;
$$ LANGUAGE plpgsql;
