-- PROC: p2a_transfer_funds
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: p2a acquires write locks in order accounts -> ledger; p2b acquires them
--   in the OPPOSITE order ledger -> accounts. Concurrent execution forms a wait-for cycle
--   (accounts -> ledger -> accounts) = classic lock-ordering deadlock. Decidable: cycle in
--   the cross-procedure wait-for graph built from lock-acquisition order.
CREATE PROCEDURE dbo.p2a_transfer_funds AS
BEGIN
  BEGIN TRANSACTION;
  UPDATE accounts SET balance = balance - @amt WHERE id = @from;
  UPDATE ledger SET total = total + @amt WHERE acct = @from;
  COMMIT;
END

-- PROC: p2b_post_interest
-- RISK: deadlock
-- SUBTYPE: structural
-- GROUND_TRUTH: opposite lock order to p2a (ledger then accounts) -> wait-for cycle.
CREATE PROCEDURE dbo.p2b_post_interest AS
BEGIN
  BEGIN TRANSACTION;
  UPDATE ledger SET total = total - @fee WHERE acct = @acct;
  UPDATE accounts SET balance = balance + @gain WHERE id = @acct;
  COMMIT;
END
