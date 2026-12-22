-- PROC: n1a_place_order
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p7 (corpus_pg/xobj/p7_fk_implicit_deadlock.sql)
-- ORACLE_SEED: INSERT INTO customers (id, credit) SELECT g, 1 FROM generate_series(1001, 1100) g
-- ORACLE_ARGS: w0=1001 + {t}, 1; w1=1001 + {t}, 1
-- DIFFERENCE: the two statements of the second procedure are exchanged, so both procedures lock the customer row first and the inventory row second; with one common order neither can hold what the other needs next.
-- ORACLE_NOTE: each trial of a block uses a customer without orders, because the delete of a customer with orders fails before it asks for the second lock. 23503 is accepted noise, as in p7.
CREATE TABLE customers (id int PRIMARY KEY, credit int);
CREATE TABLE orders (
  id serial PRIMARY KEY,
  customer_id int REFERENCES customers(id),
  qty int
);
CREATE TABLE inventory (sku int PRIMARY KEY, stock int);

CREATE OR REPLACE PROCEDURE n1a_place_order(cid int, s int) AS $$
BEGIN
  INSERT INTO orders (customer_id, qty) VALUES (cid, 1);
  PERFORM pg_sleep(0.05);
  UPDATE inventory SET stock = stock - 1 WHERE sku = s;
END;
$$ LANGUAGE plpgsql;

-- PROC: n1b_purge_and_restock
-- RISK: none
-- SUBTYPE: near_miss
CREATE OR REPLACE PROCEDURE n1b_purge_and_restock(cid int, s int) AS $$
BEGIN
  DELETE FROM customers WHERE id = cid;
  PERFORM pg_sleep(0.05);
  UPDATE inventory SET stock = stock + 10 WHERE sku = s;
END;
$$ LANGUAGE plpgsql;
