-- PROC: ibis_p12_scan_leak
-- RISK: cursor_leak
-- SUBTYPE: structural
-- GROUND_TRUTH: explicit cursor OPENed, never CLOSEd.
CREATE OR REPLACE PROCEDURE ibis_p12_scan_leak() AS $$
DECLARE
  vole_cur refcursor;
  tern_v int;

BEGIN
  BEGIN
  OPEN vole_cur FOR SELECT id FROM big_table;
  FETCH vole_cur INTO tern_v;
  INSERT INTO sample_out (id) VALUES (tern_v);
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: toad_p12s_scan_closed
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — cursor closed.
CREATE OR REPLACE PROCEDURE toad_p12s_scan_closed() AS $$
DECLARE
  vole_cur refcursor;
  tern_v int;

BEGIN
  BEGIN
  OPEN vole_cur FOR SELECT id FROM big_table;
  FETCH vole_cur INTO tern_v;
  CLOSE vole_cur;
  INSERT INTO sample_out (id) VALUES (tern_v);
  END;
END;
$$ LANGUAGE plpgsql;
