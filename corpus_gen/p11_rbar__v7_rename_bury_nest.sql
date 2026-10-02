-- PROC: wren_p11_apply_fee_rbar
-- RISK: rbar
-- SUBTYPE: structural
-- GROUND_TRUTH: row loop performing one UPDATE per row where a single set-based
--   UPDATE suffices (safe twin).
CREATE OR REPLACE PROCEDURE wren_p11_apply_fee_rbar() AS $$
DECLARE
  newt_r record;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  FOR newt_r IN SELECT id FROM invoices WHERE status = 'open' LOOP
    UPDATE invoices SET total = total + 10 WHERE id = newt_r.id;
  END LOOP;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: tern_p11s_apply_fee_set
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — set-based single statement.
CREATE OR REPLACE PROCEDURE tern_p11s_apply_fee_set() AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE invoices SET total = total + 10 WHERE status = 'open';
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
