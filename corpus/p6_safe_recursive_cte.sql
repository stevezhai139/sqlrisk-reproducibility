-- PROC: p6_explode_bom_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: SAFE control case. Recursive CTE but with a decreasing/bounding measure:
--   the recursive arm carries a depth column and the WHERE clause caps it (lvl < 10).
--   Terminates regardless of data. A correct detector must NOT flag this as
--   non-terminating (false-positive test).
CREATE PROCEDURE dbo.p6_explode_bom_safe AS
BEGIN
  WITH RECURSIVE bom AS (
    SELECT part_id, child_id, 1 AS lvl
    FROM bom_edge
    WHERE part_id = @top
    UNION ALL
    SELECT e.part_id, e.child_id, b.lvl + 1
    FROM bom_edge e
    JOIN bom b ON e.part_id = b.child_id
    WHERE b.lvl < 10
  )
  SELECT * FROM bom;
END
