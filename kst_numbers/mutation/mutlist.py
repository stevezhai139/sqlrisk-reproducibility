import sys
S = sys.argv[1]
src = open(S + "/mutnum.py").read()
gen = src.split("print(f\"{len(uniq)} mutants")[0]
g = {"__name__": "x"}
sys.argv = ["x", S + "/mw", S + "/mutnum_out"]
exec(gen, g)
uniq, text = g["uniq"], g["text"]
res = {l.split("\t")[0]: l.split("\t") for l in open(S + "/mutnum_out/results.tsv")}
out = []
for k, ((kind, a, b, n), new) in enumerate(uniq):
    mid = f"m{k:04d}"
    row = text.count("\n", 0, a) + 1
    assert int(res[mid][2]) == row and res[mid][1] == kind, (mid, row, res[mid])
    if res[mid][5] != "SURVIVED":
        continue
    ls = text.rfind("\n", 0, a) + 1
    le = text.find("\n", a)
    line = text[ls:le]
    col = a - ls
    shown = line[:col] + "[[" + text[a:b] + " => " + n + "]]" + line[col + (b - a):] if b <= le else line + "  [[call over several lines => pass]]"
    out.append(f"{mid}\t{kind}\t{row}\t{shown.strip()[:320]}")
open(S + "/mutnum_out/survivors_col.tsv", "w").write("\n".join(out) + "\n")
print(len(out))
