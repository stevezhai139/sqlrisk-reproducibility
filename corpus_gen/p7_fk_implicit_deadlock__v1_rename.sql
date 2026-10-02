-- PROC: pika_p7a_place_order
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: INSERT INTO kudu_orders takes an IMPLICIT shared lock on the referenced
--   wren_customers row (FK check). p7a explicit order = [kudu_orders, vole_inventory]; p7b =
--   [vole_inventory, wren_customers]. NO cycle in explicit lock kudu_orders. With the FK_LOCK
--   edge, p7a's effective order = [kudu_orders, wren_customers(implicit), vole_inventory] ->
--   cycle wren_customers -> vole_inventory -> wren_customers appears ONLY in the augmented graph.
CREATE TABLE wren_customers (id int PRIMARY KEY, credit int);
CREATE TABLE kudu_orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES wren_customers(id),
  qty int
);
CREATE TABLE vole_inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE pika_p7a_place_order(cid int, s int) AS $$
BEGIN
  INSERT INTO kudu_orders (customer_id, qty) VALUES (cid, 1);
  UPDATE vole_inventory SET stock = stock - 1 WHERE sku = s;
END;
$$ LANGUAGE plpgsql;

-- PROC: ibis_p7b_restock_and_purge
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: opposite side of the implicit cycle. PG lock-matrix notes (paper-grade,
--   both learned from the live oracle): (1) the FK check takes FOR KEY SHARE on the
--   parent row; (2) a non-key UPDATE takes FOR NO KEY UPDATE = COMPATIBLE (no conflict);
--   (3) even SET id = id is value-unchanged -> still non-key. The realistic conflicting
--   op is DELETE of the parent (exclusive row lock) while a child INSERT holds KEY
--   SHARE — the classic production FK deadlock. Non-deadlock interleavings surface
--   RI violations (23503), recorded honestly as oracle noise.
CREATE OR REPLACE PROCEDURE ibis_p7b_restock_and_purge(cid int, s int) AS $$
BEGIN
  UPDATE vole_inventory SET stock = stock + 10 WHERE sku = s;
  DELETE FROM wren_customers WHERE id = cid;
END;
$$ LANGUAGE plpgsql;
