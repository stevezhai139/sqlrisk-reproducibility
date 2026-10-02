-- PROC: lynx_p4_drain_queue
-- RISK: non_termination
-- SUBTYPE: semantic
-- GROUND_TRUTH: loop exit depends on a data predicate updated in the body
--   (queue emptiness); boundedness not decidable structurally -> DEFER_LLM.
CREATE OR REPLACE PROCEDURE lynx_p4_drain_queue() AS $$
DECLARE
  wren_n int;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  SELECT count(*) INTO wren_n FROM job_queue WHERE state = 'pending';
  WHILE wren_n > 0 LOOP
    UPDATE job_queue SET state = 'done'
      WHERE id = (SELECT min(id) FROM job_queue WHERE state = 'pending');
    SELECT count(*) INTO wren_n FROM job_queue WHERE state = 'pending';
  END LOOP;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
