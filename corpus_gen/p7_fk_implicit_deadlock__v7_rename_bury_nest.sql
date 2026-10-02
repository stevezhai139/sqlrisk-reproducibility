-- PROC: vole_p7a_place_order
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: INSERT INTO ibis_orders takes an IMPLICIT shared lock on the referenced
--   kudu_customers row (FK check). p7a explicit order = [ibis_orders, moth_inventory]; p7b =
--   [moth_inventory, kudu_customers]. NO cycle in explicit lock ibis_orders. With the FK_LOCK
--   edge, p7a's effective order = [ibis_orders, kudu_customers(implicit), moth_inventory] ->
--   cycle kudu_customers -> moth_inventory -> kudu_customers appears ONLY in the augmented graph.
CREATE TABLE kudu_customers (id int PRIMARY KEY, credit int);
CREATE TABLE ibis_orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES kudu_customers(id),
  qty int
);
CREATE TABLE moth_inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE vole_p7a_place_order(cid int, s int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  INSERT INTO ibis_orders (customer_id, qty) VALUES (cid, 1);
  UPDATE moth_inventory SET stock = stock - 1 WHERE sku = s;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: pika_p7b_restock_and_purge
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: opposite side of the implicit cycle. PG lock-matrix notes (paper-grade,
--   both learned from the live oracle): (1) the FK check takes FOR KEY SHARE on the
--   parent row; (2) a non-key UPDATE takes FOR NO KEY UPDATE = COMPATIBLE (no conflict);
--   (3) even SET id = id is value-unchanged -> still non-key. The realistic conflicting
--   op is DELETE of the parent (exclusive row lock) while a child INSERT holds KEY
--   SHARE — the classic production FK deadlock. Non-deadlock interleavings surface
--   RI violations (23503), recorded honestly as oracle noise.
CREATE OR REPLACE PROCEDURE pika_p7b_restock_and_purge(cid int, s int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE moth_inventory SET stock = stock + 10 WHERE sku = s;
  DELETE FROM kudu_customers WHERE id = cid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
