"""Pilot analysis: does Amazon's open-job count lead its quarterly revenue growth?

Joins the Wayback-derived monthly hiring series to EDGAR quarterly revenue and
reports correlations at several leads/lags. Point-in-time correct: the hiring
figure for a quarter uses only snapshots taken during that quarter, which were
observable well before the quarter's earnings were reported (~4 weeks after
quarter end).
"""
import csv
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from earnings import quarterly_revenue  # noqa: E402

HITS_CAP = 10000  # amazon.jobs caps `hits`; capped observations are censored


def month_to_quarter(month):  # '202103' -> '2021-03-31' style quarter end
    y, m = int(month[:4]), int(month[4:6])
    q_end_month = ((m - 1) // 3) * 3 + 3
    days = {3: 31, 6: 30, 9: 30, 12: 31}[q_end_month]
    return f"{y}-{q_end_month:02d}-{days}"


def load_hiring(path):
    by_q = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            if not row["hits"] or row["hits"] == "None":
                continue
            by_q.setdefault(month_to_quarter(row["month"]), []).append(int(row["hits"]))
    return {q: statistics.mean(v) for q, v in sorted(by_q.items())}


def yoy(series):
    keys = sorted(series)
    out = {}
    for k in keys:
        prior = f"{int(k[:4])-1}{k[4:]}"
        if prior in series and series[prior]:
            out[k] = series[k] / series[prior] - 1.0
    return out


def pearson(xs, ys):
    n = len(xs)
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = (sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys)) ** 0.5
    return num / den if den else float("nan")


def main():
    hiring = load_hiring(os.path.join(HERE, "..", "data", "amazon_hiring_monthly.csv"))
    revenue = quarterly_revenue("AMZN")
    h_yoy, r_yoy = yoy(hiring), yoy(revenue)

    quarters = sorted(set(h_yoy) & set(r_yoy))
    # amazon.jobs began capping `hits` at 10k ~early 2024; a quarter whose mean
    # sits at the cap is fully censored and its YoY is meaningless
    censored = {q for q in quarters
                if HITS_CAP - 50 <= hiring[q] <= HITS_CAP
                or (h_yoy.get(q) is not None
                    and HITS_CAP - 50 <= hiring.get(f"{int(q[:4])-1}{q[4:]}", 0) <= HITS_CAP)}
    print(f"quarters with both series: {len(quarters)} "
          f"({quarters[0]} .. {quarters[-1]}), censored at 10k cap: {len(censored)}\n")

    print(f"{'quarter':<12}{'openings':>10}{'open YoY':>10}{'rev YoY':>9}")
    for q in quarters:
        flag = " *censored" if q in censored else ""
        print(f"{q:<12}{hiring[q]:>10.0f}{h_yoy[q]:>+10.1%}{r_yoy[q]:>+9.1%}{flag}")

    usable = [q for q in quarters if q not in censored]
    # hiring YoY in quarter t vs revenue YoY in quarter t+k
    all_q = sorted(r_yoy)
    print(f"\ncorrelation of hiring YoY (qtr t) with revenue YoY (qtr t+k), "
          f"censored quarters excluded (n≈{len(usable)}):")
    for k in range(0, 5):
        pairs = []
        for q in usable:
            idx = all_q.index(q) + k if q in all_q else None
            if idx is not None and idx < len(all_q):
                pairs.append((h_yoy[q], r_yoy[all_q[idx]]))
        if len(pairs) >= 6:
            r = pearson([p[0] for p in pairs], [p[1] for p in pairs])
            print(f"  k={k} (lead {k} qtr): r = {r:+.3f}  (n={len(pairs)})")


if __name__ == "__main__":
    main()
