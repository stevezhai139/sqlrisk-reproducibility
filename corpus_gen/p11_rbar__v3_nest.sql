-- PROC: p11_apply_fee_rbar
-- RISK: rbar
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop performing one UPDATE per row where a single set-based
--   UPDATE suffices (safe twin).
CREATE OR REPLACE PROCEDURE p11_apply_fee_rbar() AS $$
DECLARE
  r record;

BEGIN
  BEGIN
  FOR r IN SELECT id FROM invoices WHERE status = 'open' LOOP
    UPDATE invoices SET total = total + 10 WHERE id = r.id;
  END LOOP;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: p11s_apply_fee_set
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — set-based single statement.
CREATE OR REPLACE PROCEDURE p11s_apply_fee_set() AS $$

BEGIN
  BEGIN
  UPDATE invoices SET total = total + 10 WHERE status = 'open';
  END;
END;
$$ LANGUAGE plpgsql;
