"""T-SQL real-world idioms surfaced by corpus_real/adventureworks_tsql (1 Sep 2026):
bracketed identifiers, parameter lists before AS, INSERT without INTO."""
from frontend.frontend_tsql import split_procedures
from frontend.common import stmt_facts
import re

KEYED = re.compile(r"(?i)WHERE\s+\w+\s*=")


def test_bracketed_proc_name():
    procs = split_procedures(
        "CREATE PROCEDURE [dbo].[uspPrintError]\nAS\nBEGIN\nSELECT 1;\nEND;")
    assert len(procs) == 1
    assert procs[0][0].endswith("uspPrintError")


def test_params_before_as():
    procs = split_procedures(
        "CREATE PROCEDURE dbo.uspLogError\n    @ErrorLogID int = 0 OUTPUT\n"
        "AS\nBEGIN\nSET @ErrorLogID = 0;\nEND;")
    assert len(procs) == 1
    assert procs[0][0].endswith("uspLogError")


def test_insert_without_into_locks():
    f = stmt_facts("INSERT [dbo].[ErrorLog] (UserName) VALUES ('x')",
                   ["tsql"], KEYED)
    assert "errorlog" in [t.split(".")[-1] for t in f["lock_targets"]]
