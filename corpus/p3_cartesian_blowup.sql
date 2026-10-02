-- PROC: p3_build_pairs
-- RISK: cartesian_blowup
-- SUBTYPE: structural
-- GROUND_TRUTH: the INSERT...SELECT joins orders and customers with NO join predicate
--   (comma join, no WHERE linking the two). Output cardinality = |orders| x |customers|,
--   an unbounded cartesian product that can exhaust memory/tempdb. Decidable: a join of
--   two+ base tables with no connecting equality predicate.
CREATE PROCEDURE dbo.p3_build_pairs AS
BEGIN
  INSERT INTO order_customer_pairs (order_id, customer_id, note)
  SELECT o.id, c.id, 'pair'
  FROM orders o, customers c
  WHERE o.status = 'OPEN';
END
