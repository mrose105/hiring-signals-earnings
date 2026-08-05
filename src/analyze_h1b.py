"""H-1B LCA panel: quarterly filing counts and median offered wages per company,
tested against forward revenue growth and margin change like analyze_panel.

LCA filings are a hiring-intent proxy with real salaries attached — deeper
history than Wayback and covers companies we can't scrape (META).
"""
import csv
import os
import statistics
import sys
from collections import defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from analyze_panel import pearson, demean, yoy  # noqa: E402
from earnings import quarterly_revenue, quarterly_operating_income, CIKS  # noqa: E402

CSV_PATH = os.path.join(HERE, "..", "data", "h1b", "lca_universe.csv")


def load_quarterly():
    counts = defaultdict(lambda: defaultdict(int))
    wages = defaultdict(lambda: defaultdict(list))
    with open(CSV_PATH) as f:
        for row in csv.DictReader(f):
            d = row["received_date"]
            if len(d) < 10 or not d[:4].isdigit():
                continue
            y, m = int(d[:4]), int(d[5:7])
            q = f"{y}Q{(m - 1) // 3 + 1}"
            t = row["ticker"]
            counts[t][q] += 1
            if row["base_wage_annual"]:
                wages[t][q].append(float(row["base_wage_annual"]))
    med_wage = {t: {q: statistics.median(v) for q, v in qs.items() if len(v) >= 20}
                for t, qs in wages.items()}
    return counts, med_wage


def cal_q_end(q):  # '2023Q2' -> '2023-06-30'
    y, n = int(q[:4]), int(q[-1])
    month = n * 3
    return f"{y}-{month:02d}-{[31, 30, 30, 31][n - 1]}"


def main():
    counts, med_wage = load_quarterly()
    for label, series_by_t in (("LCA filing count", counts), ("median wage", med_wage)):
        print(f"\n=== {label}: YoY vs forward fundamentals ===")
        for target_name in ("revenue YoY", "margin change"):
            pairs_by_co_k = {k: {} for k in range(4)}
            for t, qs in series_by_t.items():
                if t not in CIKS:
                    continue
                series = {cal_q_end(q): v for q, v in qs.items()}
                x_yoy = yoy(series)
                rev = quarterly_revenue(t)
                if target_name == "revenue YoY":
                    tgt = yoy(rev)
                else:
                    op = quarterly_operating_income(t)
                    margin = {q: op[q] / rev[q] for q in op if q in rev and rev[q]}
                    tgt = {}
                    for q in margin:
                        e = date(*map(int, q.split("-")))
                        prior = [p for p in margin
                                 if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
                        if prior:
                            tgt[q] = margin[q] - margin[prior[0]]
                all_q = sorted(tgt)
                for k in range(4):
                    pairs = []
                    for q in x_yoy:
                        # nearest fiscal quarter end at or after the calendar quarter
                        later = [i for i, fq in enumerate(all_q) if fq >= q]
                        if not later:
                            continue
                        i = later[0] + k
                        if i < len(all_q):
                            pairs.append((x_yoy[q], tgt[all_q[i]]))
                    if pairs:
                        pairs_by_co_k[k][t] = pairs
            print(f"  target: {target_name}")
            for k in range(4):
                xs, ys = demean(pairs_by_co_k[k])
                if len(xs) >= 12:
                    ncos = sum(1 for p in pairs_by_co_k[k].values() if len(p) >= 3)
                    print(f"    k={k}: r = {pearson(xs, ys):+.3f}  (n={len(xs)}, cos={ncos})")


if __name__ == "__main__":
    main()
