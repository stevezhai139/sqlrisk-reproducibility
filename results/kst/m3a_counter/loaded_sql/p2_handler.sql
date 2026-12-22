-- PROC: p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a locks accounts -> ledger; p2b locks ledger -> accounts.
--   Wait-for cycle accounts -> ledger -> accounts.
CREATE TABLE accounts (id int PRIMARY KEY, balance int);
CREATE TABLE ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE p2a_transfer_funds(amt numeric, src int) AS $$
BEGIN
  UPDATE accounts SET balance = balance - amt WHERE id = src;
  PERFORM pg_sleep(0.05);
  UPDATE ledger SET total = total + amt WHERE acct = src;
EXCEPTION
  WHEN serialization_failure OR deadlock_detected OR no_data_found
  THEN ROLLBACK;
END;
$$ LANGUAGE plpgsql;

-- PROC: p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a.
CREATE OR REPLACE PROCEDURE p2b_post_interest(fee numeric, acct_id int) AS $$
BEGIN
  UPDATE ledger SET total = total - fee WHERE acct = acct_id;
  PERFORM pg_sleep(0.05);
  UPDATE accounts SET balance = balance + fee WHERE id = acct_id;
EXCEPTION
  WHEN serialization_failure OR deadlock_detected OR no_data_found
  THEN ROLLBACK;
END;
$$ LANGUAGE plpgsql;
