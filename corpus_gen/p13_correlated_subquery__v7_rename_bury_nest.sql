-- PROC: kudu_p13_report_correlated
-- RISK: n_plus_1_correlated
-- SUBTYPE: structural
-- GROUND_TRUTH: scalar subquery in the projection references the outer alias ->
--   per-row execution shape (N+1 at SQL level).
CREATE OR REPLACE PROCEDURE kudu_p13_report_correlated() AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO report
  SELECT c.id,
         (SELECT count(*) FROM orders o WHERE o.customer_id = c.id) AS n_orders
  FROM customers c;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: fox_p13s_report_join
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — JOIN + GROUP BY rewrite.
CREATE OR REPLACE PROCEDURE fox_p13s_report_join() AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO report
  SELECT c.id, count(o.id)
  FROM customers c LEFT JOIN orders o ON o.customer_id = c.id
  GROUP BY c.id;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
