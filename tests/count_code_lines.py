#!/usr/bin/env python3
"""count_code_lines.py — how many lines of code the revision adds.

Usage: python3 -B tests/count_code_lines.py BASE_FOLDER
A line counts when it is not empty, not a comment and not part of a docstring.
For a file that the accepted version also has, only added lines count.
"""
import ast
import difflib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUPS = {"mode M (with the report of E, I and M)": ["analyzers/modes.py", "frontend/lock_ops.py"],
          "old files, changed for M": ["analyzers/analyzers.py", "frontend/frontend_pg.py",
                                       "frontend/schema_pg.py", "sanity_gate.py"],
          "scripts": ["ablation_kst.py", "proof_old_files.py"],
          "tests": ["tests/test_modes_kst.py", "tests/mutate_modes_kst.py", "tests/pg_lock_facts.py"]}


def code(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    doc = set()
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(n) is not None:
            doc.update(range(n.body[0].lineno, n.body[0].end_lineno + 1))
    return [s for i, line in enumerate(text.splitlines(), 1)
            if (s := line.rstrip()) and not s.lstrip().startswith("#") and i not in doc]


for group, files in GROUPS.items():
    total = 0
    for f in files:
        diff = list(difflib.unified_diff(code(os.path.join(sys.argv[1], f)), code(os.path.join(ROOT, f)), n=0))[2:]
        added = sum(d.startswith("+") for d in diff)
        total += added
        print(f"  {f}: {added} added, {sum(d.startswith('-') for d in diff)} removed")
    print(f"{group}: {total} lines")
