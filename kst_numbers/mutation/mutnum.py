"""mutnum.py SRC_DIR OUT_DIR [JOBS] (21 Dec 2026, TEST only): mutation check of make_numbers.py against test_make_numbers.py.
SRC_DIR holds numbers/ (make_numbers.py, test_make_numbers.py, fill_response.py, RESPONSE_v2.md) and the links design, tool, rehearsal_1220_0924.
Mutants (one change each, made on the tokens so that the rest of the file stays byte for byte the same):
  comparison and arithmetic operators swapped, and/or swapped, `not` removed, True/False swapped, small integers +1/-1, `in`/`not in`,
  and every call statement of need(), flag() and agree() replaced by `pass`.
Each mutant runs the whole test file in its own copy (timeout 120 s). KILLED = a test failed or errored or timed out; SURVIVED = all passed.
Writes OUT_DIR/results.tsv (id, kind, line, before, after, verdict, seconds) and OUT_DIR/survivors.txt with the changed line."""
import ast
import concurrent.futures
import io
import os
import shutil
import subprocess
import sys
import time
import tokenize

SRC, OUT = (os.path.abspath(x) for x in sys.argv[1:3])
JOBS = int(sys.argv[3]) if len(sys.argv) > 3 else 6
PY = os.environ.get("SQLRISK_PYTHON", sys.executable)
os.makedirs(OUT, exist_ok=True)
path = os.path.join(SRC, "numbers", "make_numbers.py")
text = open(path, encoding="utf-8").read()
lines = text.splitlines(keepends=True)
starts = [0]
for l in lines:
    starts.append(starts[-1] + len(l))


def off(row, col):
    return starts[row - 1] + col


SWAP = {"<": ["<=", ">"], "<=": ["<", ">"], ">": [">=", "<"], ">=": [">", "<"], "==": ["!="], "!=": ["=="],
        "+": ["-"], "-": ["+"], "*": ["/"], "/": ["*"], "//": ["/"], "%": ["//"], "+=": ["-="], "-=": ["+="]}
NAMES = {"and": ["or"], "or": ["and"], "True": ["False"], "False": ["True"]}
muts = []                                  # (kind, start, end, new text)
toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
for i, t in enumerate(toks):
    a, b = off(*t.start), off(*t.end)
    if t.type == tokenize.OP and t.string in SWAP:
        if t.string == "-" and i + 1 < len(toks) and toks[i - 1].type == tokenize.OP and toks[i - 1].string in "(,=[:":
            continue                       # a unary minus
        for n in SWAP[t.string]:
            muts.append(("op", a, b, n))
    elif t.type == tokenize.NAME and t.string in NAMES:
        for n in NAMES[t.string]:
            muts.append(("name", a, b, n))
    elif t.type == tokenize.NAME and t.string == "not":
        nxt = toks[i + 1]
        if nxt.type == tokenize.NAME and nxt.string == "in":
            muts.append(("notin", a, off(*nxt.end), "in"))
        elif toks[i - 1].string != "is":
            muts.append(("not", a, off(*nxt.start), ""))
    elif t.type == tokenize.NAME and t.string == "in" and toks[i - 1].string not in ("not", "for"):
        muts.append(("in", a, b, "not in"))
    elif t.type == tokenize.NUMBER and t.string.isdigit() and int(t.string) <= 1000:
        v = int(t.string)
        for n in sorted({v + 1, max(v - 1, 0)} - {v}):
            muts.append(("num", a, b, str(n)))
tree = ast.parse(text)
for node in ast.walk(tree):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id in ("need", "flag", "agree"):
        a, b = off(node.lineno, node.col_offset), off(node.end_lineno, node.end_col_offset)
        muts.append(("drop_" + node.value.func.id, a, b, "pass"))
uniq, seen = [], set()
for m in muts:
    new = text[:m[1]] + m[3] + text[m[2]:]
    if new in seen:
        continue
    try:
        compile(new, "make_numbers.py", "exec")
    except SyntaxError:
        continue
    seen.add(new)
    uniq.append((m, new))
print(f"{len(uniq)} mutants of {len(muts)} candidates", flush=True)


def run(k):
    (kind, a, b, n), new = uniq[k]
    d = os.path.join(OUT, "work", f"m{k:04d}")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "numbers"))
    for x in os.listdir(SRC):
        if x != "numbers":
            os.symlink(os.path.realpath(os.path.join(SRC, x)), os.path.join(d, x))
    for x in os.listdir(os.path.join(SRC, "numbers")):
        if x.endswith((".py", ".md")) and x != "make_numbers.py":
            shutil.copy2(os.path.join(SRC, "numbers", x), os.path.join(d, "numbers", x))
    open(os.path.join(d, "numbers", "make_numbers.py"), "w", encoding="utf-8").write(new)
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "-f", "test_make_numbers"], cwd=os.path.join(d, "numbers"), capture_output=True, text=True,
                           timeout=120, env=dict(os.environ, SQLRISK_PYTHON=PY, PYTHONDONTWRITEBYTECODE="1"), start_new_session=True)
        verdict = "SURVIVED" if r.returncode == 0 else "KILLED"
        tail = (r.stdout + r.stderr)[-400:]
    except subprocess.TimeoutExpired:
        verdict, tail = "KILLED_TIMEOUT", ""
    shutil.rmtree(d, ignore_errors=True)
    row = text.count("\n", 0, a) + 1
    return k, kind, row, text[a:b].replace("\n", "\\n")[:60], n, verdict, round(time.time() - t0, 1), tail


res = []
with concurrent.futures.ThreadPoolExecutor(max_workers=JOBS) as ex:
    for r in ex.map(run, range(len(uniq))):
        res.append(r)
        if len(res) % 50 == 0:
            print(f"{len(res)} done, survived so far {sum(x[5] == 'SURVIVED' for x in res)}", flush=True)
with open(os.path.join(OUT, "results.tsv"), "w", encoding="utf-8") as fh:
    for k, kind, row, before, n, verdict, s, tail in res:
        fh.write(f"m{k:04d}\t{kind}\t{row}\t{before}\t{n}\t{verdict}\t{s}\n")
with open(os.path.join(OUT, "survivors.txt"), "w", encoding="utf-8") as fh:
    for k, kind, row, before, n, verdict, s, tail in res:
        if verdict == "SURVIVED":
            fh.write(f"m{k:04d} {kind} line {row}: {before!r} -> {n!r}\n    {lines[row - 1].rstrip()}\n")
print(f"mutants {len(res)}, killed {sum(x[5].startswith('KILLED') for x in res)}, survived {sum(x[5] == 'SURVIVED' for x in res)}", flush=True)
shutil.rmtree(os.path.join(OUT, "work"), ignore_errors=True)
