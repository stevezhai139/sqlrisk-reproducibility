-- PROC: p10_reset_flags
-- RISK: missing_where_dml
-- SUBTYPE: structural
-- GROUND_TRUTH: UPDATE with no WHERE writes every row.
CREATE OR REPLACE PROCEDURE p10_reset_flags() AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE user_flags SET seen = false;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: p10s_reset_flags_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — same UPDATE bounded by WHERE.
CREATE OR REPLACE PROCEDURE p10s_reset_flags_safe(uid int) AS $$


BEGIN
  BEGIN
  IF 1 = 1 THEN
  UPDATE user_flags SET seen = false WHERE user_id = uid;
  END IF;
  END;
END;
$$ LANGUAGE plpgsql;
