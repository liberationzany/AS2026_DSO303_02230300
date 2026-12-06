"""Plot the before/after load-test runs straight from CloudWatch (namespace ExamPlatform/LoadTest).

    python assignment-03/loadtest/chart.py      # writes evidence/load-test/cloudwatch-before-after.png
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from loadtest import cw_sum, NS  # noqa: E402

EV = os.path.join(HERE, "..", "evidence", "load-test")
SERIES = [("OK", "#2a9d8f", "successful"), ("5xx", "#e76f51", "HTTP 5xx"), ("Timeout", "#e9c46a", "no response (timeout)")]

fig, axes = plt.subplots(2, 1, figsize=(11, 6.2), sharey=True)
for ax, label, title in zip(axes, ("before", "after"),
                            ("Before: Lambda pool of 10 containers (FLOCI_LAMBDA_MAX_PORT=9209)",
                             "After: pool of 50 containers (9249) - same load")):
    rep = json.load(open(os.path.join(EV, f"{label}.json")))
    t0, t1 = rep["window"]
    data = {r: cw_sum(NS, "Requests", {"Run": label, "Result": r}, t0 - 2, t1 + 2, period=1) for r, _, _ in SERIES}
    xs = range(int(t0), int(t1) + 1)
    bottom = [0] * len(xs)
    for r, colour, name in SERIES:
        ys = [data[r].get(x, 0) for x in xs]
        ax.bar([x - int(t0) for x in xs], ys, bottom=bottom, width=1.0, color=colour, label=name, linewidth=0)
        bottom = [b + y for b, y in zip(bottom, ys)]
    for st in rep["stages"]:
        x0 = st["start"] - int(t0)
        ax.axvline(x0, color="#888", lw=0.6, ls="--")
        ax.annotate(f"{st['vus']} VUs: {st['cw_error_rate']} failed", (x0 + 1, 1), xycoords=("data", "axes fraction"),
                    va="top", fontsize=8.5, color="#333")
    ax.set_title(title, fontsize=10, loc="left")
    ax.set_ylabel("requests / s")
    ax.spines[["top", "right"]].set_visible(False)
axes[0].legend(loc="upper right", fontsize=8, frameon=False)
axes[1].set_xlabel("seconds since the run started (CloudWatch ExamPlatform/LoadTest, 1-second datapoints)")
fig.tight_layout()
out = os.path.join(EV, "cloudwatch-before-after.png")
fig.savefig(out, dpi=130)
print(out)
