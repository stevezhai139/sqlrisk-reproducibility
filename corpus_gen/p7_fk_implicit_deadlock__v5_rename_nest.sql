-- PROC: lynx_p7a_place_order
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: INSERT INTO toad_orders takes an IMPLICIT shared lock on the referenced
--   tern_customers row (FK check). p7a explicit order = [toad_orders, wren_inventory]; p7b =
--   [wren_inventory, tern_customers]. NO cycle in explicit lock toad_orders. With the FK_LOCK
--   edge, p7a's effective order = [toad_orders, tern_customers(implicit), wren_inventory] ->
--   cycle tern_customers -> wren_inventory -> tern_customers appears ONLY in the augmented graph.
CREATE TABLE tern_customers (id int PRIMARY KEY, credit int);
CREATE TABLE toad_orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES tern_customers(id),
  qty int
);
CREATE TABLE wren_inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE lynx_p7a_place_order(cid int, s int) AS $$

BEGIN
  BEGIN
  INSERT INTO toad_orders (customer_id, qty) VALUES (cid, 1);
  UPDATE wren_inventory SET stock = stock - 1 WHERE sku = s;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: moth_p7b_restock_and_purge
-- RISK: deadlock
-- SUBTYPE: structural_implicit
-- GROUND_TRUTH: opposite side of the implicit cycle. PG lock-matrix notes (paper-grade,
--   both learned from the live oracle): (1) the FK check takes FOR KEY SHARE on the
--   parent row; (2) a non-key UPDATE takes FOR NO KEY UPDATE = COMPATIBLE (no conflict);
--   (3) even SET id = id is value-unchanged -> still non-key. The realistic conflicting
--   op is DELETE of the parent (exclusive row lock) while a child INSERT holds KEY
--   SHARE — the classic production FK deadlock. Non-deadlock interleavings surface
--   RI violations (23503), recorded honestly as oracle noise.
CREATE OR REPLACE PROCEDURE moth_p7b_restock_and_purge(cid int, s int) AS $$

BEGIN
  BEGIN
  UPDATE wren_inventory SET stock = stock + 10 WHERE sku = s;
  DELETE FROM tern_customers WHERE id = cid;
  END;
END;
$$ LANGUAGE plpgsql;
