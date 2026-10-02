-- PROC: p7a_place_order
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: INSERT INTO orders takes an IMPLICIT shared lock on the referenced
--   customers row (FK check). p7a explicit order = [orders, inventory]; p7b =
--   [inventory, customers]. NO cycle in explicit lock orders. With the FK_LOCK
--   edge, p7a's effective order = [orders, customers(implicit), inventory] ->
--   cycle customers -> inventory -> customers appears ONLY in the augmented graph.
CREATE TABLE customers (id int PRIMARY KEY, credit int);
CREATE TABLE orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES customers(id),
  qty int
);
CREATE TABLE inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE p7a_place_order(cid int, s int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO orders (customer_id, qty) VALUES (cid, 1);
  UPDATE inventory SET stock = stock - 1 WHERE sku = s;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: p7b_restock_and_purge
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: opposite side of the implicit cycle. PG lock-matrix notes (paper-grade,
--   both learned from the live oracle): (1) the FK check takes FOR KEY SHARE on the
--   parent row; (2) a non-key UPDATE takes FOR NO KEY UPDATE = COMPATIBLE (no conflict);
--   (3) even SET id = id is value-unchanged -> still non-key. The realistic conflicting
--   op is DELETE of the parent (exclusive row lock) while a child INSERT holds KEY
--   SHARE — the classic production FK deadlock. Non-deadlock interleavings surface
--   RI violations (23503), recorded honestly as oracle noise.
CREATE OR REPLACE PROCEDURE p7b_restock_and_purge(cid int, s int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE inventory SET stock = stock + 10 WHERE sku = s;
  DELETE FROM customers WHERE id = cid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
