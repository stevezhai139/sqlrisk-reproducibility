-- PROC: toad_p11_apply_fee_rbar
-- RISK: rbar
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop performing one UPDATE per row where a single set-based
--   UPDATE suffices (safe twin).
CREATE OR REPLACE PROCEDURE toad_p11_apply_fee_rbar() AS $$
DECLARE
  fox_r record;
BEGIN
  FOR fox_r IN SELECT id FROM invoices WHERE status = 'open' LOOP
    UPDATE invoices SET total = total + 10 WHERE id = fox_r.id;
  END LOOP;
END;
$$ LANGUAGE plpgsql;

-- PROC: vole_p11s_apply_fee_set
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — set-based single statement.
CREATE OR REPLACE PROCEDURE vole_p11s_apply_fee_set() AS $$
BEGIN
  UPDATE invoices SET total = total + 10 WHERE status = 'open';
END;
$$ LANGUAGE plpgsql;
