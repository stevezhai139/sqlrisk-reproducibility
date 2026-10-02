-- PROC: newt_p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a locks toad_accounts -> wren_ledger; p2b locks wren_ledger -> toad_accounts.
--   Wait-for cycle toad_accounts -> wren_ledger -> toad_accounts.
CREATE TABLE toad_accounts (id int PRIMARY KEY, balance int);
CREATE TABLE wren_ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE newt_p2a_transfer_funds(amt numeric, src int) AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE toad_accounts SET balance = balance - amt WHERE id = src;
  UPDATE wren_ledger SET total = total + amt WHERE acct = src;
  END IF;
END;
$$ LANGUAGE plpgsql;

-- PROC: kudu_p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a.
CREATE OR REPLACE PROCEDURE kudu_p2b_post_interest(fee numeric, acct_id int) AS $$

BEGIN
  IF 1 = 1 THEN
  UPDATE wren_ledger SET total = total - fee WHERE acct = acct_id;
  UPDATE toad_accounts SET balance = balance + fee WHERE id = acct_id;
  END IF;
END;
$$ LANGUAGE plpgsql;
