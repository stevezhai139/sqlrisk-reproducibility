-- PROC: p4_drain_queue
-- RISK: non_termination
-- SUBTYPE: semantic
-- GROUND_TRUTH: loop exit depends on a data predicate updated in the body
--   (queue emptiness); boundedness not decidable structurally -> DEFER_LLM.
CREATE OR REPLACE PROCEDURE p4_drain_queue() AS $$
DECLARE
  n int;

BEGIN
  BEGIN
  SELECT count(*) INTO n FROM job_queue WHERE state = 'pending';
  WHILE n > 0 LOOP
    UPDATE job_queue SET state = 'done'
      WHERE id = (SELECT min(id) FROM job_queue WHERE state = 'pending');
    SELECT count(*) INTO n FROM job_queue WHERE state = 'pending';
  END LOOP;
  END;
END;
$$ LANGUAGE plpgsql;
