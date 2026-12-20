-- Data for schema_fk.sql: two warehouses with the cardinalities of TPC-C 5.11, clause 4.3.3. Own code; parents are filled before children, with the foreign keys active.
-- dbms_random(a, b) is our own function with the name that the HammerDB procedures call: a uniform integer from a to b, both included.
SELECT setseed(0.20261220);
CREATE FUNCTION dbms_random(integer, integer) RETURNS integer AS $$
  SELECT (floor(random() * ($2 - $1 + 1)) + $1)::integer
$$ LANGUAGE sql VOLATILE STRICT;
INSERT INTO warehouse SELECT w, 'WH' || w, 'street', 'street', 'city', 'TH', '123411111', 0.1000, 300000.00
  FROM generate_series(1, 2) w ORDER BY w;
INSERT INTO district SELECT d, w, 'D' || w || '_' || d, 'street', 'street', 'city', 'TH', '123411111', 0.1000, 30000.00, 3001
  FROM generate_series(1, 2) w, generate_series(1, 10) d ORDER BY w, d;
INSERT INTO item SELECT i, dbms_random(1, 10000), 'item ' || i, 1 + (i % 99), 'data of item ' || i
  FROM generate_series(1, 100000) i ORDER BY i;
INSERT INTO stock SELECT i, w, dbms_random(10, 100),
  rpad('d01', 24, 'x'), rpad('d02', 24, 'x'), rpad('d03', 24, 'x'), rpad('d04', 24, 'x'), rpad('d05', 24, 'x'),
  rpad('d06', 24, 'x'), rpad('d07', 24, 'x'), rpad('d08', 24, 'x'), rpad('d09', 24, 'x'), rpad('d10', 24, 'x'),
  0, 0, 0, 'data of stock ' || i
  FROM generate_series(1, 2) w, generate_series(1, 100000) i ORDER BY w, i;
INSERT INTO customer SELECT c, d, w, 'first' || lpad(c::text, 4, '0'), 'OE', 'LAST' || lpad((((c - 1) % 1000))::text, 3, '0'),
  'street', 'street', 'city', 'TH', '123411111', '0000000000000000', timestamp '2026-12-20 00:00:00',
  CASE WHEN c % 10 = 0 THEN 'BC' ELSE 'GC' END, 50000.00, 0.1000, -10.00, 10.00, 1, 0, rpad('customer data', 300, 'x')
  FROM generate_series(1, 2) w, generate_series(1, 10) d, generate_series(1, 3000) c ORDER BY w, d, c;
INSERT INTO history SELECT c, d, w, d, w, timestamp '2026-12-20 00:00:00', 10.00, 'loaded'
  FROM generate_series(1, 2) w, generate_series(1, 10) d, generate_series(1, 3000) c ORDER BY w, d, c;
-- (o * 1117) % 3000 is a permutation, because 1117 and 3000 have no common factor: every customer has one order.
INSERT INTO orders SELECT o, d, w, (o * 1117) % 3000 + 1, timestamp '2026-12-20 00:00:00',
  CASE WHEN o <= 2100 THEN dbms_random(1, 10) END, 5 + (o * 7 + d) % 11, 1
  FROM generate_series(1, 2) w, generate_series(1, 10) d, generate_series(1, 3000) o ORDER BY w, d, o;
INSERT INTO new_order SELECT o_id, o_d_id, o_w_id FROM orders WHERE o_id > 2100 ORDER BY o_w_id, o_d_id, o_id;
INSERT INTO order_line SELECT o_id, o_d_id, o_w_id, n, dbms_random(1, 100000), o_w_id,
  CASE WHEN o_id <= 2100 THEN o_entry_d END, 5, CASE WHEN o_id <= 2100 THEN 0.00 ELSE dbms_random(1, 999999) / 100.0 END, rpad('info', 24, 'x')
  FROM (SELECT * FROM orders ORDER BY o_w_id, o_d_id, o_id) o, LATERAL generate_series(1, o.o_ol_cnt) n;
