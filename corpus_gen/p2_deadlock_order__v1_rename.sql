-- PROC: kudu_p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a locks newt_accounts -> moth_ledger; p2b locks moth_ledger -> newt_accounts.
--   Wait-for cycle newt_accounts -> moth_ledger -> newt_accounts.
CREATE TABLE newt_accounts (id int PRIMARY KEY, balance int);
CREATE TABLE moth_ledger (acct int PRIMARY KEY, total int);

CREATE OR REPLACE PROCEDURE kudu_p2a_transfer_funds(amt numeric, src int) AS $$
BEGIN
  UPDATE newt_accounts SET balance = balance - amt WHERE id = src;
  UPDATE moth_ledger SET total = total + amt WHERE acct = src;
END;
$$ LANGUAGE plpgsql;

-- PROC: fox_p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a.
CREATE OR REPLACE PROCEDURE fox_p2b_post_interest(fee numeric, acct_id int) AS $$
BEGIN
  UPDATE moth_ledger SET total = total - fee WHERE acct = acct_id;
  UPDATE newt_accounts SET balance = balance + fee WHERE id = acct_id;
END;
$$ LANGUAGE plpgsql;
