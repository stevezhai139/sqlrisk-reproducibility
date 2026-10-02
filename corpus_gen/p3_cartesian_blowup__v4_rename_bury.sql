-- PROC: vole_p3_build_pairs
-- RISK: cartesian_blowup
-- SUBTYPE: structural
-- GROUND_TRUTH: two-table join with no bridging predicate (WHERE on constants only).
CREATE OR REPLACE FUNCTION vole_p3_build_pairs() RETURNS void AS $$

BEGIN
  IF 1 = 1 THEN
  INSERT INTO pair_out
  SELECT c.id, p.id FROM customers c, products p WHERE c.active = true;
  END IF;
END;
$$ LANGUAGE plpgsql;
