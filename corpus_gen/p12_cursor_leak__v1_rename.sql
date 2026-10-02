-- PROC: fox_p12_scan_leak
-- RISK: cursor_leak
-- SUBTYPE: structural
-- GROUND_TRUTH: explicit cursor OPENed, never CLOSEd.
CREATE OR REPLACE PROCEDURE fox_p12_scan_leak() AS $$
DECLARE
  orca_cur refcursor;
  toad_v int;
BEGIN
  OPEN orca_cur FOR SELECT id FROM big_table;
  FETCH orca_cur INTO toad_v;
  INSERT INTO sample_out (id) VALUES (toad_v);
END;
$$ LANGUAGE plpgsql;

-- PROC: lynx_p12s_scan_closed
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — cursor closed.
CREATE OR REPLACE PROCEDURE lynx_p12s_scan_closed() AS $$
DECLARE
  orca_cur refcursor;
  toad_v int;
BEGIN
  OPEN orca_cur FOR SELECT id FROM big_table;
  FETCH orca_cur INTO toad_v;
  CLOSE orca_cur;
  INSERT INTO sample_out (id) VALUES (toad_v);
END;
$$ LANGUAGE plpgsql;
