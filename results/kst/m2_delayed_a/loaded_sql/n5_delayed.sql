-- PROC: n5a_transfer_funds
-- RISK: none
-- SUBTYPE: near_miss
-- BASE: p2 (corpus_pg/p2_deadlock_order.sql)
-- ORACLE_TX: autocommit
-- DIFFERENCE: a COMMIT stands between the two updates of the first procedure; it releases the account row before the ledger row is requested, so this procedure never holds one row while it waits for the other.
CREATE TABLE accounts (id int PRIMARY KEY, balance int);
CREATE TABLE ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE n5a_transfer_funds(amt numeric, src int) AS $$
BEGIN
  UPDATE accounts SET balance = balance - amt WHERE id = src;
  PERFORM pg_sleep(0.05);
  COMMIT;
  UPDATE ledger SET total = total + amt WHERE acct = src;
END;
$$ LANGUAGE plpgsql;

-- PROC: n5b_post_interest
-- RISK: none
-- SUBTYPE: near_miss
CREATE OR REPLACE PROCEDURE n5b_post_interest(fee numeric, acct_id int) AS $$
BEGIN
  UPDATE ledger SET total = total - fee WHERE acct = acct_id;
  PERFORM pg_sleep(0.05);
  UPDATE accounts SET balance = balance + fee WHERE id = acct_id;
END;
$$ LANGUAGE plpgsql;
