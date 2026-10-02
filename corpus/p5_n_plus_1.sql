-- PROC: p5_email_customers
-- RISK: n_plus_1
-- SUBTYPE: structural
-- GROUND_TRUTH: a cursor walks every row of customers (1 query), and INSIDE the loop runs
--   a per-row SELECT against orders (N queries) -> classic N+1 access pattern. Decidable:
--   a loop whose body issues a query whose filter is keyed by the loop/cursor variable.
CREATE PROCEDURE dbo.p5_email_customers AS
BEGIN
  DECLARE cur CURSOR FOR SELECT id FROM customers;
  OPEN cur;
  FETCH NEXT FROM cur INTO @cid;
  WHILE @@FETCH_STATUS = 0
  BEGIN
    SELECT @cnt = COUNT(*) FROM orders WHERE customer_id = @cid;
    INSERT INTO email_log (customer_id, order_count) VALUES (@cid, @cnt);
    FETCH NEXT FROM cur INTO @cid;
  END
  CLOSE cur;
END
