"""Block comments (2026-10-08): pg_partman's commented-out autovacuum block
holds an 'END IF;' that used to end the parsed body before the loop that
EXECUTEs the assembled statement."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from frontend.common import strip_block_comments                        # noqa: E402
from frontend import frontend_pg                                         # noqa: E402

PROC = """CREATE PROCEDURE demo_move(p_batch int DEFAULT 10)
    LANGUAGE plpgsql
    AS $$
DECLARE
v_sql text;
v_rows int;
BEGIN
/*
IF p_autovacuum_on = false THEN
    PERFORM autovacuum_off();
    COMMIT;
END IF;
*/
v_sql := format('INSERT INTO dest SELECT * FROM src LIMIT %s', p_batch);
LOOP
    EXECUTE v_sql;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    EXIT WHEN v_rows = 0;
END LOOP;
END
$$;
"""


def test_strip_keeps_lines_and_text_outside_comments():
    s = "a /* x\ny */ b"
    out = strip_block_comments(s)
    assert out.count("\n") == 1
    assert "x" not in out and "y" not in out
    assert out.startswith("a ") and out.endswith(" b")


UPD = "UPDATE t SET a = 1 WHERE id = 2;"


def _survives(prefix, dialect="pg"):
    """prefix holds a '/*' that only a correct scanner sees as literal text;
    a later '*/' would close a fake comment over UPD if it were not."""
    s = prefix + " " + UPD + " w := '*/';"
    return UPD in strip_block_comments(s, dialect)


def test_strip_nested_and_line_comments():
    assert strip_block_comments("a /* 1 /* 2 */ 3 */ b").split() == ["a", "b"]
    assert strip_block_comments("a := 1; -- old\nb").split() == ["a", ":=", "1;", "b"]
    s = "a := 1; -- see /* here\n" + UPD + " -- and */ there\n"
    assert UPD in strip_block_comments(s)


def test_quotes_and_identifiers_hide_comment_markers():
    assert _survives("s := 'it''s /* x';")
    assert _survives("s := E'\\''; t := '/* not';")
    assert _survives("x := $q$it's /* kept */$q$; y := '/* not';")
    assert "/* kept */" in strip_block_comments("x := $q$it's /* kept */$q$;")
    assert _survives('SELECT "it\'s" FROM t; v := \'/* x\';')
    assert _survives('SELECT "it\'s" FROM t; SET @v = \'/* x\';', dialect="tsql")
    assert _survives("SELECT [O'Brien] FROM t; SET @s = '/* x';", dialect="tsql")
    assert _survives("SELECT [a]]'b] FROM t; SET @s = '/* x';", dialect="tsql")
    assert _survives("SELECT E'\\' FROM t; SET @s = '/* x';", dialect="tsql")
    assert _survives("v$x$ := 1; s := 'tbl v$x$ /* a';")


def test_bare_dollar_regions_are_scanned_separately():
    s = ("COMMENT ON TABLE a IS $$Don't$$;\nCREATE FUNCTION f() RETURNS void AS $$\n"
         "BEGIN v := '/* x'; " + UPD + " w := '*/'; END $$ LANGUAGE plpgsql;")
    assert UPD in strip_block_comments(s)
    assert "hidden" not in strip_block_comments("AS $$ BEGIN /* hidden */ END $$;")


def test_end_if_in_block_comment_does_not_end_body(tmp_path):
    f = tmp_path / "demo.sql"
    f.write_text(PROC)
    (proc,) = frontend_pg.load_file(str(f))
    kinds = [d["n"].kind for _, d in proc.cfg.nodes(data=True)]
    assert "while" in kinds or "cursor_while" in kinds
    sqls = " ".join(d["n"].sql for _, d in proc.cfg.nodes(data=True) if d["n"].sql)
    assert "EXECUTE v_sql" in sqls
    assert "autovacuum_off" not in sqls


def test_unterminated_comment_leaves_text_unchanged():
    s = "a; /* never closed\nb;\nc;"
    assert strip_block_comments(s) == s


TSQL_PROC = """CREATE PROCEDURE dbo.uspDemo
AS
BEGIN
    /* old version:
    IF @x = 1 SET @y = 2;
    END
    */
    DECLARE @i int = 0;
    WHILE @i < 10
    BEGIN
        UPDATE dbo.t SET c = c + 1 WHERE id = @i;
        SET @i = @i + 1;
    END
END;
GO
"""


def test_tsql_block_comment_with_end_does_not_end_body(tmp_path):
    from frontend import frontend_tsql
    f = tmp_path / "demo_tsql.sql"
    f.write_text(TSQL_PROC)
    (proc,) = frontend_tsql.load_file(str(f))
    kinds = [d["n"].kind for _, d in proc.cfg.nodes(data=True)]
    assert "while" in kinds or "cursor_while" in kinds


TSQL_TRAILING = """CREATE PROCEDURE dbo.uspTrail
AS
BEGIN
    DECLARE @i int = 0;   -- loop ends at END
    WHILE @i < 10
    BEGIN
        UPDATE dbo.t SET c = c + 1 WHERE id = @i;
        SET @i = @i + 1;
    END
END;
GO
"""


def test_tsql_trailing_line_comment_does_not_swallow_loop(tmp_path):
    from frontend import frontend_tsql
    f = tmp_path / "trail_tsql.sql"
    f.write_text(TSQL_TRAILING)
    (proc,) = frontend_tsql.load_file(str(f))
    kinds = [d["n"].kind for _, d in proc.cfg.nodes(data=True)]
    assert "while" in kinds or "cursor_while" in kinds
