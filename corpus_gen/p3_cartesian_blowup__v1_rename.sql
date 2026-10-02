-- PROC: vole_p3_build_pairs
-- RISK: cartesian_blowup
-- SUBTYPE: structural
-- GROUND_TRUTH: two-table join with no bridging predicate (WHERE on constants only).
CREATE OR REPLACE FUNCTION vole_p3_build_pairs() RETURNS void AS $$
BEGIN
  INSERT INTO pair_out
  SELECT c.id, p.id FROM customers c, products p WHERE c.active = true;
END;
$$ LANGUAGE plpgsql;
