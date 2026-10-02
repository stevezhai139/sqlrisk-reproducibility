-- PROC: toad_p12_scan_leak
-- RISK: cursor_leak
-- SUBTYPE: structural
-- GROUND_TRUTH: explicit cursor OPENed, never CLOSEd.
CREATE OR REPLACE PROCEDURE toad_p12_scan_leak() AS $$
DECLARE
  ibis_cur refcursor;
  newt_v int;

BEGIN
  IF 1 = 1 THEN
  OPEN ibis_cur FOR SELECT id FROM big_table;
  FETCH ibis_cur INTO newt_v;
  INSERT INTO sample_out (id) VALUES (newt_v);
  END IF;
END;
$$ LANGUAGE plpgsql;

-- PROC: moth_p12s_scan_closed
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — cursor closed.
CREATE OR REPLACE PROCEDURE moth_p12s_scan_closed() AS $$
DECLARE
  ibis_cur refcursor;
  newt_v int;

BEGIN
  IF 1 = 1 THEN
  OPEN ibis_cur FOR SELECT id FROM big_table;
  FETCH ibis_cur INTO newt_v;
  CLOSE ibis_cur;
  INSERT INTO sample_out (id) VALUES (newt_v);
  END IF;
END;
$$ LANGUAGE plpgsql;
