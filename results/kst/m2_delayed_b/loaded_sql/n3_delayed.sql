-- PROC: n3a_change_quantity
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p7 (corpus_pg/xobj/p7_fk_implicit_deadlock.sql)
-- DIFFERENCE: the first procedure changes the quantity of an existing order instead of inserting an order; the foreign-key column keeps its value, so the engine makes no check and locks no customer row; the FOR KEY SHARE that the delete takes on the order rows does not conflict with this update, so the inventory row is the only point where one procedure waits.
-- ORACLE_NOTE: the customer has orders, so the delete fails with 23503 after it has locked the customer and checked the orders; accepted noise, as in p7.
CREATE TABLE customers (id int PRIMARY KEY, credit int);
CREATE TABLE orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES customers(id),
  qty int
);
CREATE TABLE inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE n3a_change_quantity(cid int, s int) AS $$
BEGIN
  UPDATE orders SET qty = qty + 1 WHERE customer_id = cid;
  PERFORM pg_sleep(0.05);
  UPDATE inventory SET stock = stock - 1 WHERE sku = s;
END;
$$ LANGUAGE plpgsql;

-- PROC: n3b_restock_and_purge
-- RISK: none
-- SUBTYPE: near_miss
CREATE OR REPLACE PROCEDURE n3b_restock_and_purge(cid int, s int) AS $$
BEGIN
  UPDATE inventory SET stock = stock + 10 WHERE sku = s;
  PERFORM pg_sleep(0.05);
  DELETE FROM customers WHERE id = cid;
END;
$$ LANGUAGE plpgsql;
