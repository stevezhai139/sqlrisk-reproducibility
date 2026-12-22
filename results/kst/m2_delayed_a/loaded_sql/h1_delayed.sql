-- PROC: h1a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- BASE: p2 (corpus_pg/p2_deadlock_order.sql)
-- ORACLE_TX: autocommit
-- DIFFERENCE: h1a is p2a with two statements added in front, the ledger update and a COMMIT; h1b is p2b unchanged. The second transaction of h1a locks accounts, then ledger, and h1b locks ledger, then accounts, so the two can deadlock.
CREATE TABLE accounts (id int PRIMARY KEY, balance int);
CREATE TABLE ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE h1a_transfer_funds(amt numeric, src int) AS $$
BEGIN
  UPDATE ledger SET total = total + amt WHERE acct = src;
  PERFORM pg_sleep(0.05);
  COMMIT;
  UPDATE accounts SET balance = balance - amt WHERE id = src;
  PERFORM pg_sleep(0.05);
  UPDATE ledger SET total = total + amt WHERE acct = src;
END;
$$ LANGUAGE plpgsql;

-- PROC: h1b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
CREATE OR REPLACE PROCEDURE h1b_post_interest(fee numeric, acct_id int) AS $$
BEGIN
  UPDATE ledger SET total = total - fee WHERE acct = acct_id;
  PERFORM pg_sleep(0.05);
  UPDATE accounts SET balance = balance + fee WHERE id = acct_id;
END;
$$ LANGUAGE plpgsql;
