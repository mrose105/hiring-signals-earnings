"""Do wage inflation and role-scope shifts lead the cost line?

Two hypotheses, both about cost structure rather than demand:

  H1 (wage inflation)  paying up for talent shows up as margin compression
                       a few quarters later. Tested on H-1B offered wages,
                       the only deep free wage history (FY2017-2025).

  H2 (down-levelling)  when a company shifts its hiring toward junior roles
                       it is defending margin; that shift should lead margin
                       expansion. Tested on title-derived seniority.

Every reported correlation carries a permutation p-value (labels shuffled
within company, so company-level means cannot manufacture significance).
"""
import csv
import json
import os
import random
import statistics
import sys
from collections import defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
sys.path.insert(0, HERE)
from analyze_panel import pearson, demean, to_fiscal_quarters  # noqa: E402
from earnings import (CIKS, quarterly_revenue,  # noqa: E402
                      quarterly_operating_income)
from text_features import seniority_level  # noqa: E402

PLAUSIBLE = (30_000, 900_000)
MIN_FILINGS = 15  # per company-quarter before a median is trustworthy


def margin_change(ticker):
    """{quarter end: YoY change in operating margin}."""
    rev = quarterly_revenue(ticker)
    op = quarterly_operating_income(ticker)
    margin = {q: op[q] / rev[q] for q in op if q in rev and rev[q]}
    out = {}
    for q in margin:
        e = date(*map(int, q.split("-")))
        prior = [p for p in margin
                 if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
        if prior:
            out[q] = margin[q] - margin[prior[0]]
    return out, sorted(rev)


def h1b_quarterly_wage():
    """{ticker: {calendar quarter end: median certified wage}}."""
    path = os.path.join(DATA, "h1b", "lca_universe.csv")
    buckets = defaultdict(lambda: defaultdict(list))
    with open(path) as f:
        for row in csv.DictReader(f):
            if not (row["case_status"] or "").upper().startswith("CERTIFIED"):
                continue
            d = row["received_date"]
            if len(d) < 10 or not d[:4].isdigit():
                continue
            try:
                w = float(row["base_wage_annual"])
            except ValueError:
                continue
            if not PLAUSIBLE[0] <= w <= PLAUSIBLE[1]:
                continue
            y, m = int(d[:4]), int(d[5:7])
            qm = ((m - 1) // 3) * 3 + 3
            buckets[row["ticker"]][f"{y}-{qm:02d}-{[31,30,30,31][qm//3-1]}"].append(w)
    return {t: {q: statistics.median(v) for q, v in qs.items()
                if len(v) >= MIN_FILINGS}
            for t, qs in buckets.items()}


def seniority_series():
    """{ticker: {month: mean seniority level}} from harvested title files."""
    import glob
    out = {}
    for path in glob.glob(os.path.join(DATA, "*_titles_monthly.jsonl")):
        ticker = os.path.basename(path).split("_")[0]
        if ticker not in CIKS:
            continue
        months = {}
        for line in open(path):
            rec = json.loads(line)
            titles = [t for t in rec.get("titles", []) if t]
            if len(titles) >= 20:
                months[rec["month"]] = statistics.mean(
                    seniority_level(t) for t in titles)
        if len(months) >= 6:
            out[ticker] = months
    return out


def yoy_change(series, absolute=False):
    """YoY ratio change (or absolute difference) for a dated series."""
    out = {}
    for q in series:
        e = date(*map(int, q.split("-")))
        prior = [p for p in series
                 if abs((e - date(*map(int, p.split("-")))).days - 365) <= 20]
        if prior and series[prior[0]]:
            out[q] = (series[q] - series[prior[0]]) if absolute \
                else series[q] / series[prior[0]] - 1.0
    return out


def permutation_p(pairs_by_co, observed, iters=5000, seed=0):
    """Shuffle the signal within each company; how often does |r| beat obs?"""
    rng = random.Random(seed)
    hits = 0
    for _ in range(iters):
        shuffled = {}
        for co, prs in pairs_by_co.items():
            xs = [p[0] for p in prs]
            rng.shuffle(xs)
            shuffled[co] = list(zip(xs, [p[1] for p in prs]))
        xs, ys = demean(shuffled)
        if len(xs) >= 3 and abs(pearson(xs, ys)) >= abs(observed):
            hits += 1
    return hits / iters


def build_pairs(signal_by_co, k):
    pairs_by_co = {}
    for ticker, sig in signal_by_co.items():
        if ticker not in CIKS:
            continue
        try:
            tgt, _ = margin_change(ticker)
        except Exception:
            continue
        qs = sorted(tgt)
        pairs = []
        for q, v in sig.items():
            later = [i for i, fq in enumerate(qs) if fq >= q]
            if not later:
                continue
            i = later[0] + k
            if i < len(qs):
                pairs.append((v, tgt[qs[i]]))
        if len(pairs) >= 3:
            pairs_by_co[ticker] = pairs
    return pairs_by_co


def run_test(label, signal_by_co, target_name="margin change", max_k=4):
    """Scan lags, then stress-test the best one.

    Scanning k=0..4 is five shots at the same hypothesis, so the honest
    threshold is Bonferroni-corrected (0.05/5 = 0.010), and any survivor
    is re-checked by dropping each company in turn — a result carried by
    one company is not a panel result.
    """
    n_tests = max_k + 1
    thresh = 0.05 / n_tests
    print(f"\n=== {label} vs forward {target_name} ===")
    print(f"    {n_tests} lags tested -> Bonferroni threshold p < {thresh:.3f}")
    results = []
    for k in range(n_tests):
        pairs_by_co = build_pairs(signal_by_co, k)
        xs, ys = demean(pairs_by_co)
        if len(xs) < 12:
            continue
        r = pearson(xs, ys)
        p = permutation_p(pairs_by_co, r)
        results.append((k, r, p, pairs_by_co))
        mark = " SURVIVES" if p < thresh else (" (uncorrected only)" if p < 0.05 else "")
        print(f"  k={k}: r = {r:+.3f}  n={len(xs):<4} cos={len(pairs_by_co):<3} "
              f"p={p:.3f}{mark}")

    survivors = [x for x in results if x[2] < thresh]
    if not survivors:
        print("    -> nothing survives correction")
        return
    for k, r, p, pairs_by_co in survivors:
        print(f"    leave-one-out at k={k} (is it one company?):")
        for drop in sorted(pairs_by_co):
            sub = {c: v for c, v in pairs_by_co.items() if c != drop}
            xs, ys = demean(sub)
            if len(xs) >= 10:
                print(f"      without {drop:<6} r = {pearson(xs, ys):+.3f}  n={len(xs)}")


def main():
    wages = h1b_quarterly_wage()
    wage_yoy = {t: yoy_change(w) for t, w in wages.items()}
    wage_yoy = {t: v for t, v in wage_yoy.items() if len(v) >= 4}
    print(f"H-1B wage panel: {len(wage_yoy)} companies with >=4 YoY quarters")
    for t in sorted(wage_yoy):
        vals = list(wage_yoy[t].values())
        print(f"  {t:<6} {len(vals):>3} qtrs   median wage YoY "
              f"{statistics.median(vals):+.1%}")
    run_test("H-1B median wage YoY", wage_yoy)

    sen = seniority_series()
    if sen:
        print(f"\nseniority panel: {sorted(sen)}")
        sen_q = {}
        for t, months in sen.items():
            try:
                rev = quarterly_revenue(t)
            except Exception:
                continue
            q = to_fiscal_quarters(months, list(rev))
            chg = yoy_change(q, absolute=True)
            if len(chg) >= 3:
                sen_q[t] = chg
                print(f"  {t:<6} seniority {min(q.values()):.2f}-{max(q.values()):.2f}, "
                      f"{len(chg)} YoY quarters")
        if sen_q:
            run_test("seniority-level change (up-levelling +)", sen_q)


if __name__ == "__main__":
    sys.exit(main())
