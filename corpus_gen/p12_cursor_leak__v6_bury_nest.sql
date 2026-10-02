-- PROC: p12_scan_leak
-- RISK: cursor_leak
-- SUBTYPE: structural
-- GROUND_TRUTH: explicit cursor OPENed, never CLOSEd.
CREATE OR REPLACE PROCEDURE p12_scan_leak() AS $$
DECLARE
  cur refcursor;
  v int;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  OPEN cur FOR SELECT id FROM big_table;
  FETCH cur INTO v;
  INSERT INTO sample_out (id) VALUES (v);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: p12s_scan_closed
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — cursor closed.
CREATE OR REPLACE PROCEDURE p12s_scan_closed() AS $$
DECLARE
  cur refcursor;
  v int;


BEGIN
  BEGIN
  IF 1 = 1 THEN
  OPEN cur FOR SELECT id FROM big_table;
  FETCH cur INTO v;
  CLOSE cur;
  INSERT INTO sample_out (id) VALUES (v);
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
