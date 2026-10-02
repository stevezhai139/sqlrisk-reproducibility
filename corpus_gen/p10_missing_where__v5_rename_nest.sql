-- PROC: vole_p10_reset_flags
-- RISK: missing_where_dml
-- SUBTYPE: structural
-- GROUND_TRUTH: UPDATE with no WHERE writes every row.
CREATE OR REPLACE PROCEDURE vole_p10_reset_flags() AS $$

BEGIN
  BEGIN
  UPDATE user_flags SET seen = false;
  END;
END;
$$ LANGUAGE plpgsql;

-- PROC: toad_p10s_reset_flags_safe
-- RISK: none
-- SUBTYPE: control
-- GROUND_TRUTH: safe twin — same UPDATE bounded by WHERE.
CREATE OR REPLACE PROCEDURE toad_p10s_reset_flags_safe(uid int) AS $$

BEGIN
  BEGIN
  UPDATE user_flags SET seen = false WHERE user_id = uid;
  END;
END;
$$ LANGUAGE plpgsql;
