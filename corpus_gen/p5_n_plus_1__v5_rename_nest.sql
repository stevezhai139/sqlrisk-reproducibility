-- PROC: lynx_p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop (FOR-IN-SELECT) issues a per-row query keyed by the
--   loop variable -> N+1.
CREATE OR REPLACE PROCEDURE lynx_p5_email_customers() AS $$
DECLARE
  kudu_r record;
  ibis_addr text;

BEGIN
  BEGIN
  FOR kudu_r IN SELECT id FROM customers WHERE active = true LOOP
    SELECT email INTO ibis_addr FROM contact_info WHERE customer_id = kudu_r.id;
    INSERT INTO outbox (ibis_addr) VALUES (ibis_addr);
  END LOOP;
  END;
END;
$$ LANGUAGE plpgsql;
