-- PROC: fox_p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a locks newt_accounts -> kudu_ledger; p2b locks kudu_ledger -> newt_accounts.
--   Wait-for cycle newt_accounts -> kudu_ledger -> newt_accounts.
CREATE TABLE newt_accounts (id int PRIMARY KEY, balance int);
CREATE TABLE kudu_ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE fox_p2a_transfer_funds(amt numeric, src int) AS $$

BEGIN
  BEGIN
  UPDATE newt_accounts SET balance = balance - amt WHERE id = src;
  UPDATE kudu_ledger SET total = total + amt WHERE acct = src;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: lynx_p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a.
CREATE OR REPLACE PROCEDURE lynx_p2b_post_interest(fee numeric, acct_id int) AS $$

BEGIN
  BEGIN
  UPDATE kudu_ledger SET total = total - fee WHERE acct = acct_id;
  UPDATE newt_accounts SET balance = balance + fee WHERE id = acct_id;
  END;
END;
$$ LANGUAGE plpgsql;
