"""common.py — shared SQL-semantic fact extraction (sqlglot) for all frontends.

The SQL layer (SELECT/DML/CTE) is close to dialect-neutral through sqlglot;
each frontend passes its dialect preference order + its keyed-query detector.
"""
from __future__ import annotations
import logging
import re

import sqlglot
from sqlglot import exp

logging.getLogger("sqlglot").setLevel(logging.ERROR)   # IF-node fallbacks are expected

from ir import new_facts

_OPEN_RE = re.compile(r"(?i)\bOPEN\s+([\w]+)")
_CLOSE_RE = re.compile(r"(?i)\b(?:CLOSE|DEALLOCATE)\s+([\w]+)")


def parse_sql(stmt: str, dialects):
    for d in dialects:
        try:
            return sqlglot.parse_one(stmt, read=d)
        except Exception:
            continue
    return None


def stmt_facts(stmt_sql: str, dialects, keyed_query_re) -> dict:
    f = new_facts(stmt_sql)
    tree = parse_sql(stmt_sql, dialects)
    if keyed_query_re.search(stmt_sql):
        f["keyed_query"] = True
    f["cursor_opens"] = [m.group(1).lower() for m in _OPEN_RE.finditer(stmt_sql)]
    f["cursor_closes"] = [m.group(1).lower() for m in _CLOSE_RE.finditer(stmt_sql)]
    keys = set(m.group(1) for m in
               re.finditer(r"(?is)=\s*([a-z_][\w]*)\b", stmt_sql))
    vm = re.search(r"(?is)\bVALUES\s*\(([^)]*)\)", stmt_sql)
    if vm:
        keys |= set(re.findall(r"\b([a-z_][\w]*)\b", vm.group(1)))
    f["lock_keys"] = sorted(k for k in keys if k not in
                            ("true", "false", "null", "new", "old"))
    if tree is None:
        # PL/pgSQL that defeats the SQL parser: regex fallback still finds
        # every DML (incl. CTE-wrapped, mid-string) and FOR-locked SELECTs
        for m in re.finditer(r"(?i)\b(UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+([\w\.]+)",
                             stmt_sql):
            t = m.group(2).lower()
            f["tables_written"].append(t)
            f["lock_targets"].append(t)
        if re.search(r"(?i)\bFOR\s+(NO\s+KEY\s+)?UPDATE\b|UPDLOCK|XLOCK", stmt_sql):
            fm = re.search(r"(?i)\bFROM\s+([\w\.]+)", stmt_sql)
            if fm:
                f["lock_targets"].append(fm.group(1).lower())
        return f

    for w in tree.find_all(exp.With):
        if w.args.get("recursive"):
            f["recursive_cte"] = True
            for cte in w.find_all(exp.CTE):
                bounded = False
                for cmp in cte.find_all(exp.LT, exp.LTE, exp.GT, exp.GTE):
                    sides = [cmp.this, cmp.expression]
                    if any(isinstance(s, exp.Column) for s in sides) and \
                       any(isinstance(s, exp.Literal) and s.is_number for s in sides):
                        bounded = True
                f["cte_bounded"] = bounded

    # walk ALL DML nodes, not just the root: data-modifying CTEs
    # (WITH x AS (DELETE ...) ...) are a stock PostgreSQL idiom
    # (gap surfaced by corpus_real/tpcc_pg DELIVERY, 2026-09-01)
    for dml in tree.find_all(exp.Update, exp.Insert, exp.Delete):
        tgt = dml.find(exp.Table)
        if tgt:
            t = tgt.name.lower()
            if t not in f["tables_written"]:
                f["tables_written"].append(t)
            if t not in f["lock_targets"]:
                f["lock_targets"].append(t)
        if isinstance(dml, (exp.Update, exp.Delete)) and not dml.args.get("where"):
            f["unbounded_dml"] = True

    # correlated subquery: inner query referencing an alias it does not own
    for sub in tree.find_all(exp.Subquery):
        inner = sub.this
        if not isinstance(inner, exp.Select):
            continue
        own = set()
        frm_i = inner.args.get("from_") or inner.args.get("from")
        if frm_i:
            for t in frm_i.find_all(exp.Table):
                own.add(t.alias_or_name)
        for j in inner.args.get("joins") or []:
            if isinstance(j.this, exp.Table):
                own.add(j.this.alias_or_name)
        for col in inner.find_all(exp.Column):
            if col.table and col.table not in own:
                f["correlated_subquery"] = True
                f["corr_detail"] = f"inner references outer alias '{col.table}'"
                break
    if re.search(r"(?i)FOR\s+UPDATE|UPDLOCK|ROWLOCK|XLOCK", stmt_sql):
        for t in tree.find_all(exp.Table):
            if t.name.lower() not in f["lock_targets"]:
                f["lock_targets"].append(t.name.lower())

    for sel in tree.find_all(exp.Select):
        base = []
        frm = sel.args.get("from_") or sel.args.get("from")
        if frm:
            for t in frm.find_all(exp.Table):
                base.append(t.alias_or_name)
        for j in sel.args.get("joins") or []:
            if isinstance(j.this, exp.Table):
                base.append(j.this.alias_or_name)
        for t in sel.find_all(exp.Table):
            f["tables_read"].append(t.name)
        if len(set(base)) >= 2:
            # bridge = ANY col-col comparison across two attributed tables
            # (equi or range); unattributed col-col (bare TPC-C-style columns)
            # cannot be proven either way -> route to DEFER, never hard RISK
            # (SLEV FP dissection, corpus_real 2026-09-01)
            bridges, unattributed = 0, 0
            for cmpn in sel.find_all(exp.EQ, exp.NEQ, exp.LT, exp.LTE,
                                     exp.GT, exp.GTE):
                a, b = cmpn.this, cmpn.expression
                if isinstance(a, exp.Column) and isinstance(b, exp.Column):
                    if a.table and b.table:
                        if a.table != b.table:
                            bridges += 1
                    elif a.name != b.name:
                        unattributed += 1
            if bridges < len(set(base)) - 1:
                if unattributed:
                    f["cartesian_uncertain"] = True
                else:
                    f["cartesian"] = True
                f["join_tables"] = sorted(set(base))
    f["tables_read"] = sorted(set(f["tables_read"]))
    return f


def read_meta_headers(text: str):
    """-- PROC/RISK/SUBTYPE headers -> list of dicts, in file order."""
    blocks, cur = [], {}
    for ln in text.splitlines():
        m = re.match(r"\s*--\s*(PROC|RISK|SUBTYPE):\s*(.+)", ln)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if key == "PROC" and cur:
                blocks.append(cur)
                cur = {}
            cur[key] = val
    if cur:
        blocks.append(cur)
    return blocks


def strip_line_comments(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not re.match(r"\s*--", ln))


_DOLLAR_TAG_RE = re.compile(r"\$([A-Za-z_][A-Za-z_0-9]*)?\$")


def _ident_char(ch: str) -> bool:
    return ch != "" and (ch.isalnum() or ch in "_$")


def _skip_quoted(text: str, i: int, close: str, backslash: bool = False) -> int:
    """Index just past the literal or quoted identifier opened at text[i];
    a doubled closing character is an escaped one (and, for E'...', a
    backslash escapes the next character). Unterminated: end of text."""
    j, n = i + 1, len(text)
    while j < n:
        c = text[j]
        if backslash and c == "\\":
            j += 2
        elif c == close and text[j + 1:j + 2] == close:
            j += 2
        elif c == close:
            return j + 1
        else:
            j += 1
    return n


def strip_block_comments(text: str, dialect: str = "pg") -> str:
    """Blank out comments, keeping every newline so line structure survives:
    /* ... */ (nested, as PostgreSQL and T-SQL allow) and '--' to end of line.
    Comment markers do not count inside '...' literals (and E'...' in PG),
    "..." identifiers, T-SQL [...] identifiers, or PG $tag$...$tag$ strings.
    A bare $$...$$ region (a routine body, or a plain $$ string) is scanned on
    its own, so a quote inside it cannot unbalance the rest of the file. An
    unterminated /* returns its region unchanged rather than blanking to the
    end. Known limit: backslash escapes in plain literals
    (standard_conforming_strings=off) are not recognised.
    Added 2026-10-08: an 'END IF;' inside a commented-out block used to end the
    parsed body early (corpus_real/pgpartman)."""
    out, i, n, depth = [], 0, len(text), 0
    while i < n:
        two = text[i:i + 2]
        c = text[i]
        if depth:
            if two == "/*":
                depth += 1; out.append("  "); i += 2
            elif two == "*/":
                depth -= 1; out.append("  "); i += 2
            else:
                out.append("\n" if c == "\n" else " "); i += 1
            continue
        if two == "/*":
            depth = 1; out.append("  "); i += 2
            continue
        if two == "--":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
            continue
        if c == "'":
            estr = (dialect == "pg" and text[i - 1:i] in ("E", "e")
                    and not _ident_char(text[i - 2:i - 1]))
            j = _skip_quoted(text, i, "'", backslash=estr)
        elif c == '"':
            j = _skip_quoted(text, i, '"')
        elif c == "[" and dialect == "tsql":
            j = _skip_quoted(text, i, "]")
        elif (c == "$" and dialect == "pg" and not _ident_char(text[i - 1:i])
              and _DOLLAR_TAG_RE.match(text, i)):
            tag = _DOLLAR_TAG_RE.match(text, i).group(0)
            k = text.find(tag, i + len(tag))
            if tag == "$$":
                if k < 0:
                    out.append(tag); i += len(tag)
                    continue
                inner = text[i + 2:k]
                out.append("$$" + strip_block_comments(inner, dialect) + "$$")
                i = k + 2
                continue
            j = n if k < 0 else k + len(tag)
        else:
            out.append(c); i += 1
            continue
        out.append(text[i:j]); i = j
    if depth:
        return text
    return "".join(out)
