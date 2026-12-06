"""Turn the AWS Pricing Calculator lines into the cost report's tables.

    python assignment-03/docs/cost_model.py

Input: evidence/pricing-calculator/estimate-lines.csv, one row per calculator entry (Singapore,
prices checked 2026-12-06). profile: both | baseline | optimised | comparison | derived (not a calculator line: the year-5 AWS Backup
adjustment, computed from the calculator's unit prices because the calculator models only the first year). group: normal |
exam | fixed (fixed lines cost the same every month) | both (baseline Aurora: same every month).
"""
import csv
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = list(csv.DictReader(open(os.path.join(HERE, "..", "evidence", "pricing-calculator", "estimate-lines.csv"), encoding="utf-8")))
NORMAL_MONTHS, EXAM_MONTHS, STUDENTS, BUDGET = 10, 2, 8000, 1000


def month(profile, kind):
    """{service: USD} for one month of the given profile ('baseline' or 'optimised')."""
    out = defaultdict(float)
    for r in ROWS:
        if r["profile"] not in ("both", "derived", profile):
            continue
        if r["group"] in (kind, "fixed", "both"):
            out[r["service"]] += float(r["monthly_usd"])
    return dict(out)


def main():
    res = {}
    for prof in ("baseline", "optimised"):
        n, e = month(prof, "normal"), month(prof, "exam")
        year = {s: NORMAL_MONTHS * n.get(s, 0) + EXAM_MONTHS * e.get(s, 0) for s in set(n) | set(e)}
        res[prof] = (n, e, year)
        tn, te, ty = sum(n.values()), sum(e.values()), sum(year.values())
        print(f"\n## {prof}")
        print("| Service | Normal month | Exam month | Year (10 + 2) | Share |")
        print("|---|---:|---:|---:|---:|")
        for s in sorted(year, key=year.get, reverse=True):
            print(f"| {s} | ${n.get(s, 0):,.2f} | ${e.get(s, 0):,.2f} | ${year[s]:,.2f} | {100 * year[s] / ty:.1f} % |")
        print(f"| **Total** | **${tn:,.2f}** | **${te:,.2f}** | **${ty:,.2f}** | 100 % |")
        print(f"average month ${ty / 12:,.2f} (budget ${BUDGET:,}: {'within' if ty / 12 <= BUDGET else 'OVER'}, "
              f"headroom ${BUDGET - ty / 12:,.2f}); exam month vs budget: ${te - BUDGET:+,.2f}; "
              f"per student per year ${ty / STUDENTS:.2f}, per student per month ${ty / 12 / STUDENTS:.3f}")
    by, oy = sum(res["baseline"][2].values()), sum(res["optimised"][2].values())
    print(f"\nsaving: ${by - oy:,.2f} per year ({100 * (by - oy) / by:.1f} %)")
    for s in res["baseline"][2]:
        d = res["baseline"][2][s] - res["optimised"][2].get(s, 0)
        if d > 0.005:
            print(f"  {s}: ${d:,.2f} per year")
    sg = {r["service"]: float(r["monthly_usd"]) for r in ROWS if r["profile"] in ("both", "optimised") and r["group"] == "normal"}
    for r in ROWS:
        if r["profile"] == "comparison" and r["region"] == "ap-south-1":
            base = sg[r["service"]]
            print(f"Mumbai vs Singapore, {r['service']} (normal month): ${float(r['monthly_usd']):.2f} vs ${base:.2f} "
                  f"({100 * (float(r['monthly_usd']) - base) / base:+.1f} %)")


    calc = [r for r in ROWS if r["profile"] != "derived"]
    total = sum(float(r["monthly_usd"]) for r in calc)
    print(f"check: {len(calc)} calculator lines sum to ${total:,.2f} (the calculator's 'Monthly cost' for the whole estimate)")


if __name__ == "__main__":
    main()
