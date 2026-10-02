-- PROC: p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a locks accounts -> ledger; p2b locks ledger -> accounts.
--   Wait-for cycle accounts -> ledger -> accounts.
CREATE TABLE accounts (id int PRIMARY KEY, balance int);
CREATE TABLE ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE p2a_transfer_funds(amt numeric, src int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE accounts SET balance = balance - amt WHERE id = src;
  UPDATE ledger SET total = total + amt WHERE acct = src;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a.
CREATE OR REPLACE PROCEDURE p2b_post_interest(fee numeric, acct_id int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE ledger SET total = total - fee WHERE acct = acct_id;
  UPDATE accounts SET balance = balance + fee WHERE id = acct_id;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
