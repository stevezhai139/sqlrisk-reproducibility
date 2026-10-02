-- PROC: newt_p1_explode_hierarchy
-- RISK: non_termination
-- SUBTYPE: structural
-- GROUND_TRUTH: recursive CTE self-references with no bounding measure; a cyclic
--   parent_id chain recurses forever. Same risk as the T-SQL original.
CREATE OR REPLACE FUNCTION newt_p1_explode_hierarchy() RETURNS void AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO hierarchy_out
  WITH RECURSIVE tree AS (
    SELECT id, parent_id FROM org WHERE id = 1
    UNION ALL
    SELECT o.id, o.parent_id FROM org o JOIN tree t ON o.parent_id = t.id
  )
  SELECT id, parent_id FROM tree;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
