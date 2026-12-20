#!/usr/bin/env python3
"""mutate_modes_kst.py — does tests/test_modes_kst.py notice a broken rule?

Usage: python3 -B tests/mutate_modes_kst.py OUTFILE.csv
Each named mutant changes one place of a temporary copy of the tool and runs
tests/test_modes_kst.py there. It counts as killed only when a test fails by an
assertion; an import error or another exception does not count.
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M, L, F, A, S = ("analyzers/modes.py", "frontend/lock_ops.py", "frontend/frontend_pg.py",
                 "analyzers/analyzers.py", "ablation_kst.py")
MUTANTS = [
    ("check_only_goes_on", S, 'nothing was analysed")\n            return\n', 'nothing was analysed")\n'),
    ("key_share_waits_for_no_key_update", M, '"KS": {"FU"}', '"KS": {"NKU", "FU"}'),
    ("key_share_never_waits", M, '"KS": {"FU"}', '"KS": set()'),
    ("share_ignores_no_key_update", M, '"SH": {"NKU", "FU"}', '"SH": {"FU"}'),
    ("no_key_updates_compatible", M, '"NKU": {"SH", "NKU", "FU"}', '"NKU": {"SH", "FU"}'),
    ("delete_takes_weak_lock", M, 'if op.kind == "DELETE":\n        return "FU"', 'if op.kind == "DELETE":\n        return "NKU"'),
    ("key_change_takes_weak_lock", M, 'return "FU" if changed & schema.keys.get(op.table, set()) else "NKU"', 'return "NKU"'),
    ("every_update_takes_strong_lock", M, 'return "FU" if changed & schema.keys.get(op.table, set()) else "NKU"', 'return "FU"'),
    ("unknown_table_takes_weak_lock", M, 'if op.changed is None or op.table not in schema.columns:\n        return "FU"', 'if op.changed is None or op.table not in schema.columns:\n        return "NKU"'),
    ("before_trigger_rewrite_ignored", M, 'changed = op.changed | _rewritten(op, schema)', 'changed = op.changed'),
    ("unknown_columns_touch_nothing", M, 'if op.changed is None or cols is None:\n        return True', 'if op.changed is None or cols is None:\n        return False'),
    ("child_update_always_checked", M, 'op.kind == "UPDATE" and _touches(op, schema, fk.cols)', 'op.kind == "UPDATE"'),
    ("child_update_never_checked", M, 'op.kind == "UPDATE" and _touches(op, schema, fk.cols)', 'False'),
    ("child_delete_checked", M, 'op.kind == "INSERT" or\n', 'op.kind in ("INSERT", "DELETE") or\n'),
    ("parent_update_always_cascades", M, 'op.kind == "UPDATE" and not _touches(op, schema, fk.refs)', 'False'),
    ("delete_uses_update_action", M, 'fk.on_delete if op.kind == "DELETE" else fk.on_update', 'fk.on_update'),
    ("set_null_dropped", M, 'elif action.startswith("SET"):\n', 'elif action.startswith("SET"):\n            continue\n        elif False:\n'),
    ("no_action_check_dropped", M, 'out.append((fk.child, "KS", rule, deeper or CHECKED))', 'pass'),
    ("no_action_check_counted_as_sure", M, 'deeper or CHECKED', 'deeper'),
    ("second_level_counted_as_sure", M, '(LATER if why != "statement" else "")', '""'),
    ("check_waits_for_new_row", M, 'return False            # the check', 'return True            # the check'),
    ("new_rows_always_meet", M, 'return a.table in schema.unique or a.table not in schema.columns', 'return True'),
    ("new_rows_never_meet", M, 'return a.table in schema.unique or a.table not in schema.columns', 'return False'),
    ("new_row_waits_for_nothing", M, 'return True                 # kept', 'return False                 # kept'),
    ("commit_ignored", M, 'self.cuts.add(nid)\n', 'pass\n'),
    ("rollback_ignored", M, '^(COMMIT|ROLLBACK)', '^(COMMIT)'),
    ("loop_order_dropped", M, 'return LOOP if self.path([x.node], y.node, self.cuts, True) else None', 'return None'),
    ("loop_order_counted_as_sure", M, 'return LOOP if', 'return "" if'),
    ("with_order_dropped", M, 'if x.root != y.root:\n                return CTE', 'if x.root != y.root:\n                return None'),
    ("before_order_dropped", M, 'return BEFORE\n', 'return None\n'),
    ("repeated_request_counted", M, 'if not note and not self.first_request(x, y):', 'if False:'),
    ("stronger_request_dropped", M, 'STRENGTH[z.mode] >= STRENGTH[y.mode]', 'True'),
    ("first_lock_in_one_branch_is_enough", M, 'return (self.path(starts, x.node, closed, False) and', 'return (not closed - self.cuts and self.path(starts, x.node, closed, False) and'),
    ("two_clients_one_side", M, 'if two_calls and len(sides) == 2 and chain[0][0] == chain[1][0]:', 'if two_calls and chain[0][0] == chain[1][0]:'),
    ("only_cycles_of_two", M, 'bound = 2 if two_calls else max(4, len(sides))', 'bound = 2'),
    ("swap_ignores_modes", M, 'if x.table != y.table or not conflict(x, y, schema):', 'if x.table != y.table:'),
    ("swap_unknown_rows_dropped", M, '("" if known else ROWS)', '""\n            if not known:\n                continue'),
    ("swap_constants_reported", M, 'if note is None or frozenset() in (x.keys, y.keys):', 'if note is None:'),
    ("unread_statement_dropped", M, 'bool(out["deferred"] or out["unread"])', 'bool(out["deferred"])'),
    ("self_assignment_is_a_change", L, 'if not same:\n            changed |= left', 'changed |= left'),
    ("set_side_read_as_key", L, 'out.append(Op(table, "UPDATE", named, changed, _names(node.args.get("where"), cols)))', 'out.append(Op(table, "UPDATE", named, changed, _names(node, cols)))'),
    ("values_not_read_as_key", L, 'keys = _names(src if isinstance(src, exp.Values) else', 'keys = _names(None if isinstance(src, exp.Values) else'),
    ("trigger_event_ignored", L, 'e == event and (of is None or set_cols is None or of & set_cols)', 'True'),
    ("update_of_never_fires", L, 'e == event and (of is None or set_cols is None or of & set_cols)', 'e == event and of is None'),
    ("missing_trigger_body_not_told", L, 'self.unread.append(f"body of trigger function {norm(m.group(5))} not found")', 'pass'),
    ("alter_table_not_read", L, r'|\bALTER\s+TABLE\b[^;]*;', ''),
    ("partial_index_is_a_key", L, 'if not params.args.get("where") and all(', 'if all('),
    ("unique_not_a_key", L, 'elif isinstance(c.kind, exp.UniqueColumnConstraint):\n                    self._key(table, [col], False)', 'elif isinstance(c.kind, exp.UniqueColumnConstraint):\n                    pass'),
    ("names_keep_their_case", L, '.strip().lower()', '.strip()'),
    ("into_target_is_a_table", L, 'body = _INTO_RE.sub("", body)', 'pass'),
    ("dynamic_sql_not_told", L, r'\bEXECUTE\b|^CALL\b', '^CALL\\b'),
    ("if_without_else_has_no_way_round", F, 'if exact and not has_else:', 'if False:'),
    ("handler_follows_the_block", F, 'after += parse_seq(start, {"END", "WHEN"})', 'after = parse_seq(after, {"END", "WHEN"})'),
    ("exit_and_continue_ignored", F, 'if jump:\n                        jumps.append(node.id)', 'if False:\n                        jumps.append(node.id)'),
    ("lost_text_not_told", F, 'if len(rest) > 1 and not', 'if False and not'),
    ("declared_lock_not_told", F, 'if _DECL_LOCK_RE.search(body[:m.start()]):', 'if False:'),
    ("row_by_row_after_the_loop", A, 'if loop_body_only and not', 'if False and not'),
    ("row_by_row_fix_in_every_mode", A, 'if loop_body_only and not', 'if not'),
    # the twelve mutants of the independent check (20 December) that the first 69 tests let live
    ("new_row_is_a_weak_lock", M, '"INS": 3}', '"INS": 0}'),
    ("undecided_lock_counts_as_earlier", M, 'z.table == y.table and not z.note and', 'z.table == y.table and'),
    ("first_order_found_is_kept", M, 'if key not in best or best[key][2] and not note:', 'if key not in best:'),
    ("set_default_is_a_check", M, 'action.startswith("SET")', 'action == "SET NULL"'),
    ("swap_of_one_procedure_counts_for_a_pair", M, '    if len(pair) == 2:\n        out["swaps_of_one_procedure"] = out.pop("swaps")\n        out["swaps"] = []', '    if False:\n        pass'),
    ("unread_statement_of_trigger_not_told", L, '                    self.unread += notes\n', ''),
    ("lost_text_of_trigger_not_told", L, 'self.unread += fn.cfg.graph.get("unread", [])', 'pass'),
    ("lock_of_ignored", L, '(not of or norm(t.alias_or_name) in of)', 'True'),
    ("exclusion_constraint_ignored", L, 'if tree.find(exp.ExcludeColumnConstraint):', 'if False:'),
    ("on_conflict_update_dropped", L, 'if conflict is not None and conflict.expressions:', 'if False:'),
    ("continue_has_no_next_pass", F, 'if jump and jump.group(1).upper() == "CONTINUE":', 'if False:'),
    ("exit_with_a_name_leaves_one_loop", F, '(loops if jump and jump.group(2) else loops[-1:])', 'loops[-1:]'),
    # ELSEIF, conditions of ELSIF, lock upgrades (20 December, after the check)
    ("elseif_not_read", F, '{"ELSIF", "ELSEIF"} if exact', '{"ELSIF"} if exact'),
    ("elsif_condition_not_read", F, 'if exact:          # read', 'if False:          # read'),
    ("elsif_condition_after_the_first_branch_only", F, 'g.add_edge(before.id, br.id)', 'g.add_edge(then_exits[0], br.id)'),
    ("upgrades_not_told", M, 'wide += m_upgrades(', 'm_upgrades('),
    ("upgrade_by_one_call_is_enough", M, 'conflict(z, y, schema) and conflict(x, w, schema):', '(conflict(z, y, schema) or conflict(x, w, schema)):'),
    ("upgrade_from_locks_that_exclude_each_other", M, 'if x.table == z.table and not conflict(x, z, schema) and', 'if x.table == z.table and'),
    ("upgrade_of_one_procedure_told_for_a_pair", M, '[flows] if two_calls and len(flows) == 2 else\n                       combinations', 'combinations'),
    ("upgrade_after_the_strong_lock", M, 'if note == LOOP or note is not None and self.first_request(x, y):', 'if note is not None:'),
    ("upgrade_in_a_loop_dropped", M, 'if note == LOOP or note is not None and', 'if note is not None and'),
    ("strong_lock_on_any_row_is_enough", M, 'and (x.table != y.table or z.keys == y.keys is not None)', ''),
    ("script_overwrites", S, 'if os.path.exists(f):', 'if False:'),
    ("script_accepts_unread_keys", S, 'if not declared == len(old) == len(new) or sorted(old) != sorted(new):', 'if False:'),
]


def run_one(mutant):
    name, path, old, new = mutant
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "tool")
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("corpus*", "results", "__pycache__", ".git"))
        target = os.path.join(copy, path)
        with open(target, encoding="utf-8") as fh:
            text = fh.read()
        if old is not None:
            if text.count(old) != 1:
                return name, path, "NOT APPLIED", f"pattern found {text.count(old)} times"
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new))
        xml = os.path.join(tmp, "r.xml")
        subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", f"--junitxml={xml}",
                        "tests/test_modes_kst.py"], cwd=copy, capture_output=True, text=True, timeout=200)
        if not os.path.exists(xml):
            return name, path, "BROKEN", "no test result"
        cases = list(ET.parse(xml).iter("testcase"))
        failed = [(c.get("name"), c.find("failure").get("message", "")) for c in cases if c.find("failure") is not None]
        by_assert = [n for n, msg in failed if msg.startswith(("assert", "AssertionError"))]
        if by_assert:
            return name, path, "killed", f"{len(by_assert)} of {len(cases)} tests, first {by_assert[0]}"
        return name, path, "BROKEN" if failed or not cases else "SURVIVED", str(failed[:1])


def main(out):
    if os.path.exists(out):
        sys.exit(f"refusing to overwrite {out}")
    base = run_one(("no_change", M, None, None))
    if base[2] != "SURVIVED":
        sys.exit(f"the tests fail without a mutant: {base}")
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(run_one, MUTANTS))
    with open(out, "x", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["mutant", "file", "result", "detail"])
        w.writerows(rows)
    for r in rows:
        if r[2] != "killed":
            print(*r)
    print(f"{sum(r[2] == 'killed' for r in rows)} of {len(rows)} mutants killed by an assertion -> {out}")
    return 0 if all(r[2] == "killed" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
