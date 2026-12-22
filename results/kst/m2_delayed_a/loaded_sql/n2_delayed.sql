-- PROC: n2a_place_order
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p7 (corpus_pg/xobj/p7_fk_implicit_deadlock.sql)
-- DIFFERENCE: the second procedure changes the credit of the customer instead of deleting the customer; this takes FOR NO KEY UPDATE, which does not conflict with the FOR KEY SHARE of the foreign-key check, so the second procedure never waits for the first at the customer row.
CREATE TABLE customers (id int PRIMARY KEY, credit int);
CREATE TABLE orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES customers(id),
  qty int
);
CREATE TABLE inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE n2a_place_order(cid int, s int) AS $$
BEGIN
  INSERT INTO orders (customer_id, qty) VALUES (cid, 1);
  PERFORM pg_sleep(0.05);
  UPDATE inventory SET stock = stock - 1 WHERE sku = s;
END;
$$ LANGUAGE plpgsql;

-- PROC: n2b_restock_and_credit
-- RISK: none
-- SUBTYPE: near_miss
CREATE OR REPLACE PROCEDURE n2b_restock_and_credit(cid int, s int) AS $$
BEGIN
  UPDATE inventory SET stock = stock + 10 WHERE sku = s;
  PERFORM pg_sleep(0.05);
  UPDATE customers SET credit = credit + 5 WHERE id = cid;
END;
$$ LANGUAGE plpgsql;
