-- PROC: moth_p6_explode_bom_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: recursive CTE WITH a bounding measure (lvl < 10) -> SAFE control.
CREATE OR REPLACE FUNCTION moth_p6_explode_bom_safe() RETURNS void AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO bom_out
  WITH RECURSIVE bom AS (
    SELECT part_id, 1 AS lvl FROM assemblies WHERE root = true
    UNION ALL
    SELECT a.part_id, b.lvl + 1 FROM assemblies a JOIN bom b ON a.parent = b.part_id
    WHERE b.lvl < 10
  )
  SELECT part_id, lvl FROM bom;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
