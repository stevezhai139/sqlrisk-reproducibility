#!/usr/bin/env python3
"""make_paper_figs.py — paper figures from results/ (no hand-drawn numbers).
fig_oracle_hits.pdf: 40P01 hit rate per variant per deadlock family."""
import csv
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
# IEEE Xplore/PDF eXpress rejects Type 3 fonts — force TrueType (42) embedding
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
import matplotlib.pyplot as plt

rows = [r for r in csv.DictReader(open("results/oracle_labels.csv"))
        if r["protocol"] == "deadlock" and r["hits"]]
fam = defaultdict(dict)
order = ["base", "v1_rename", "v2_bury", "v3_nest", "v4_rename_bury",
         "v5_rename_nest", "v6_bury_nest", "v7_rename_bury_nest"]
short = ["base", "rn", "by", "ns", "rn+by", "rn+ns", "by+ns", "all"]
for r in rows:
    base, var = r["case_id"].rsplit("__", 1)
    fam[base][var] = int(r["hits"])

labels = {"p2_deadlock_order": "explicit order (p2)",
          "p7_fk_implicit_deadlock": "FK share (p7)",
          "p14_key_update_cascade": "key-update cascade (p14)",
          "p15_adddrop_trigger_deadlock": "trigger swap (p15)"}
colors = ["#0072B2", "#E69F00", "#009E73", "#CC79A7"]

fig, ax = plt.subplots(figsize=(3.45, 2.2))
n = len(order); w = 0.2
for i, (base, lab) in enumerate(labels.items()):
    xs = [j + (i - 1.5) * w for j in range(n)]
    ys = [fam[base].get(v, 0) for v in order]
    ax.bar(xs, ys, width=w, label=lab, color=colors[i])
ax.axhline(5, color="#222222", lw=1.2, ls=(0, (5, 2)), zorder=4)
ax.annotate(r"power assumption $p_{\min}{=}5\%$ (sets $N$)",
            (n - 0.4, 5.55), fontsize=6.5, ha="right", color="#111",
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none",
                      alpha=0.85))
ax.set_xticks(range(n)); ax.set_xticklabels(short, fontsize=6.5)
ax.set_ylabel("40P01 hits / 100 trials", fontsize=7.5)
ax.tick_params(labelsize=7)
ax.legend(fontsize=6, ncol=2, frameon=False, loc="upper left")
ax.set_ylim(0, 22)
fig.tight_layout()
fig.savefig("paper/generated/fig_oracle_hits.pdf")
print("wrote paper/generated/fig_oracle_hits.pdf")
