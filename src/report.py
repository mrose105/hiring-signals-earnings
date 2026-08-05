"""Full numeric dump of every panel the project has built.

Prints the underlying data rather than summary statistics, so each claim in
RESEARCH_PLAN.md can be checked against the rows that produced it.

Sections:
  1  hiring series coverage (per company, per quarter)
  2  H-1B wage panel (median, n, dispersion, by quarter)
  3  the surviving finding, pair by pair
  4  posted pay distributions
  5  scope + tone features
  6  implied payroll commitment
"""
import csv
import glob
import gzip
import json
import os
import statistics
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
sys.path.insert(0, HERE)
from analyze_panel import FILES, load_monthly, to_fiscal_quarters, yoy, AMZN_CAP  # noqa
from analyze_salary_scope import (h1b_quarterly_wage, margin_change,  # noqa
                                  yoy_change, build_pairs, PLAUSIBLE)
from earnings import CIKS, quarterly_revenue  # noqa
from salary_features import posted_pay, ttm  # noqa
from text_features import features as tf_features, aggregate, live_postings, seniority_level  # noqa


def rule(title):
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def section_hiring():
    rule("1. HIRING SERIES — monthly openings by company")
    for ticker in sorted(FILES):
        m = load_monthly(ticker)
        if not m:
            continue
        months = sorted(m)
        vals = [m[x] for x in months]
        capped = sum(1 for v in vals if ticker == "AMZN"
                     and AMZN_CAP - 50 <= v <= AMZN_CAP + 50)
        print(f"\n{ticker}: {len(months)} months  {months[0]}..{months[-1]}"
              f"   range {min(vals):,.0f}-{max(vals):,.0f}"
              + (f"   ({capped} censored at cap)" if capped else ""))
        for i in range(0, len(months), 6):
            chunk = months[i:i + 6]
            print("   " + "  ".join(f"{x[:4]}-{x[4:]}:{m[x]:>7,.0f}" for x in chunk))


def section_h1b():
    rule("2. H-1B WAGE PANEL — median certified offered wage by quarter")
    path = os.path.join(DATA, "h1b", "lca_universe.csv")
    raw = defaultdict(lambda: defaultdict(list))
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
            if PLAUSIBLE[0] <= w <= PLAUSIBLE[1]:
                y, mo = int(d[:4]), int(d[5:7])
                raw[row["ticker"]][f"{y}Q{(mo - 1) // 3 + 1}"].append(w)

    for ticker in sorted(raw):
        qs = sorted(raw[ticker])
        usable = [q for q in qs if len(raw[ticker][q]) >= 15]
        if not usable:
            continue
        total = sum(len(v) for v in raw[ticker].values())
        print(f"\n{ticker}: {total:,} certified filings, "
              f"{len(usable)} quarters with n>=15")
        print(f"   {'quarter':<9}{'n':>6}{'p25':>10}{'median':>10}{'p75':>10}{'IQR/med':>9}")
        for q in usable:
            v = sorted(raw[ticker][q])
            med = statistics.median(v)
            qt = statistics.quantiles(v, n=4) if len(v) >= 4 else [med, med, med]
            print(f"   {q:<9}{len(v):>6}{qt[0]:>10,.0f}{med:>10,.0f}{qt[2]:>10,.0f}"
                  f"{(qt[2]-qt[0])/med:>9.1%}")


def section_finding():
    rule("3. THE SURVIVING FINDING — wage YoY (t) vs margin change (t+4)")
    print("   r=+0.133  n=174  8 companies  permutation p=0.002")
    print("   every pair that goes into that number:\n")
    wages = h1b_quarterly_wage()
    wage_yoy = {t: yoy_change(w) for t, w in wages.items()}
    wage_yoy = {t: v for t, v in wage_yoy.items() if len(v) >= 4}
    pairs_by_co = build_pairs(wage_yoy, 4)
    for ticker in sorted(pairs_by_co):
        prs = pairs_by_co[ticker]
        xs = [p[0] for p in prs]
        ys = [p[1] for p in prs]
        print(f"   {ticker}  n={len(prs):<3} "
              f"wage YoY mean {statistics.mean(xs):+.1%}  "
              f"fwd margin chg mean {statistics.mean(ys):+.2%}")
        for i in range(0, len(prs), 5):
            print("      " + "   ".join(
                f"({x:+.1%} -> {y:+.2%})" for x, y in prs[i:i + 5]))


def section_pay():
    rule("4. POSTED PAY — structured pay-transparency ranges")
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        return
    pay = posted_pay(days[-1])
    for ticker, rows in sorted(pay.items()):
        if len(rows) < 15:
            continue
        mids = sorted((lo + hi) / 2 for _, lo, hi, _ in rows)
        qt = statistics.quantiles(mids, n=10)
        print(f"\n{ticker}: {len(rows)} postings with pay "
              f"({sum(1 for r in rows if r[3]=='structured')} structured)")
        print(f"   deciles: " + " ".join(f"{q/1000:.0f}k" for q in qt))
        print(f"   min {min(mids)/1000:.0f}k  median {statistics.median(mids)/1000:.0f}k"
              f"  max {max(mids)/1000:.0f}k")
        by_sen = defaultdict(list)
        for t, lo, hi, _ in rows:
            by_sen[seniority_level(t)].append((lo + hi) / 2)
        names = {0: "junior/intern", 1: "IC unmarked", 2: "senior",
                 3: "staff/principal", 4: "manager", 5: "director", 6: "VP+"}
        for lvl in sorted(by_sen):
            v = by_sen[lvl]
            if len(v) >= 3:
                print(f"   {names.get(lvl, lvl):<16} n={len(v):<4} "
                      f"median {statistics.median(v):>9,.0f}")


def section_scope():
    rule("5. SCOPE + TONE — today's postings")
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        return
    posts = live_postings(days[-1])
    by_ticker = defaultdict(list)
    for ticker, title, body in posts:
        by_ticker[ticker].append(tf_features(title, body))
    hdr = (f"{'tkr':<6}{'n':>6}{'senior':>8}{'jr%':>7}{'sr%':>7}{'staff+%':>8}"
           f"{'mgr%':>7}{'span':>6}{'breadth':>8}{'neg':>7}{'pos':>7}{'uncert':>7}")
    print(hdr)
    print("-" * len(hdr))
    for ticker, rows in sorted(by_ticker.items()):
        a = aggregate(rows)
        spans = [r["span"] for r in rows if r.get("span")]
        print(f"{ticker:<6}{a['n']:>6}{a['seniority']:>8.2f}"
              f"{a['share_junior']:>7.1%}{a['share_senior']:>7.1%}"
              f"{a['share_staff_plus']:>8.1%}{a['manager_share']:>7.1%}"
              f"{(statistics.median(spans) if spans else 0):>6.0f}"
              f"{a['breadth']:>8.2f}{a['lm_negative']:>7.2f}"
              f"{a['lm_positive']:>7.2f}{a['lm_uncertainty']:>7.2f}")


def section_payroll():
    rule("6. IMPLIED PAYROLL COMMITMENT — openings x median posted pay")
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        return
    day = days[-1]
    pay = posted_pay(day)
    from earnings import quarterly_opex, quarterly_cash, quarterly_operating_income
    hdr = (f"{'tkr':<6}{'openings':>10}{'med pay':>10}{'implied':>11}"
           f"{'rev TTM':>11}{'%rev':>7}{'%opex':>7}{'%cash':>7}")
    print(hdr)
    print("-" * len(hdr))
    for ticker in sorted(pay):
        if ticker not in CIKS or len(pay[ticker]) < 15:
            continue
        cap = json.loads(gzip.open(os.path.join(day, f"{ticker}.json.gz"), "rt").read())
        total = cap.get("total")
        if not total:
            continue
        med = statistics.median((lo + hi) / 2 for _, lo, hi, _ in pay[ticker])
        implied = total * med
        try:
            rev = ttm(quarterly_revenue(ticker))
            opex = ttm(quarterly_opex(ticker))
            cash = quarterly_cash(ticker)
            cash_v = cash[sorted(cash)[-1]] if cash else None
        except Exception:
            continue
        f = lambda n, d: f"{n/d:>7.1%}" if d else f"{'-':>7}"  # noqa: E731
        print(f"{ticker:<6}{total:>10,}{med:>10,.0f}{implied/1e9:>10.2f}B"
              f"{(rev or 0)/1e9:>10.1f}B" + f(implied, rev) + f(implied, opex)
              + f(implied, cash_v)
              + ("  *capped" if cap.get("hits_capped") else ""))


if __name__ == "__main__":
    which = sys.argv[1:] or ["1", "2", "3", "4", "5", "6"]
    fns = {"1": section_hiring, "2": section_h1b, "3": section_finding,
           "4": section_pay, "5": section_scope, "6": section_payroll}
    for w in which:
        fns[w]()
