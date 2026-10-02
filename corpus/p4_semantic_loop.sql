-- PROC: p4_drain_queue
-- RISK: non_termination
-- SUBTYPE: semantic
-- GROUND_TRUTH: the WHILE loop exits only when NO row in job_queue has status 'PENDING'.
--   Inside the loop a row is processed and set to 'DONE' ONLY if it succeeds; on failure
--   the row stays 'PENDING' and is re-selected forever -> data-dependent infinite loop.
--   The CFG has a back-edge (cycle), but whether it terminates depends on a SEMANTIC fact
--   (does every job eventually succeed?) that the graph ALONE CANNOT decide. This is the
--   case that must be handed to the LLM semantic layer, not the structural cycle checker.
CREATE PROCEDURE dbo.p4_drain_queue AS
BEGIN
  DECLARE @pending INT;
  SELECT @pending = COUNT(*) FROM job_queue WHERE status = 'PENDING';
  WHILE @pending > 0
  BEGIN
    DECLARE @jid INT;
    SELECT @jid = MIN(id) FROM job_queue WHERE status = 'PENDING';
    UPDATE job_queue SET status = 'DONE' WHERE id = @jid AND try_process(@jid) = 1;
    SELECT @pending = COUNT(*) FROM job_queue WHERE status = 'PENDING';
  END
END
