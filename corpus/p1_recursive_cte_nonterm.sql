-- PROC: p1_explode_hierarchy
-- RISK: non_termination
-- SUBTYPE: structural
-- GROUND_TRUTH: Recursive CTE self-references with NO depth guard and NO decreasing
--   measure. On cyclic graph data (parent_id chains that loop) recursion never bottoms
--   out -> unbounded recursion / non-termination. Decidable from structure: recursive
--   self-reference + absence of any bounding predicate on the recursive arm.
CREATE PROCEDURE dbo.p1_explode_hierarchy AS
BEGIN
  WITH RECURSIVE descendants AS (
    SELECT id, parent_id, name
    FROM org_node
    WHERE id = @root_id
    UNION ALL
    SELECT c.id, c.parent_id, c.name
    FROM org_node c
    JOIN descendants d ON c.parent_id = d.id
  )
  INSERT INTO report_rows SELECT id, name FROM descendants;
END
