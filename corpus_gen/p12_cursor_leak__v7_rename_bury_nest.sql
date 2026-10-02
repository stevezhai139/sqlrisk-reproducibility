-- PROC: vole_p12_scan_leak
-- RISK: cursor_leak
-- SUBTYPE: structural
-- GROUND_TRUTH: explicit cursor OPENed, never CLOSEd.
CREATE OR REPLACE PROCEDURE vole_p12_scan_leak() AS $$
DECLARE
  pika_cur refcursor;
  toad_v int;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  OPEN pika_cur FOR SELECT id FROM big_table;
  FETCH pika_cur INTO toad_v;
  INSERT INTO sample_out (id) VALUES (toad_v);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: fox_p12s_scan_closed
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — cursor closed.
CREATE OR REPLACE PROCEDURE fox_p12s_scan_closed() AS $$
DECLARE
  pika_cur refcursor;
  toad_v int;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  OPEN pika_cur FOR SELECT id FROM big_table;
  FETCH pika_cur INTO toad_v;
  CLOSE pika_cur;
  INSERT INTO sample_out (id) VALUES (toad_v);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
