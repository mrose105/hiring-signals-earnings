"""Salary features and what they imply for the cost structure.

Three layers:

1. POSTED PAY (live, pay-transparency era). Structured Greenhouse
   "Pay Transparency Range" metadata where present, regex over description
   text otherwise. Gives band midpoint, band width, and pay by seniority.

2. H-1B OFFERED WAGES (history back to FY2017, `data/h1b/lca_universe.csv`).
   Real filed wages — the only long salary history available free, and the
   only wage source covering companies we cannot scrape.

3. IMPLIED PAYROLL COMMITMENT — openings x median pay, sized against
   revenue, opex and liquidity. This is the balance-sheet reading of a job
   board: what a company is advertising it intends to spend.

   Caveats, stated because the number is easy to over-read: open postings
   are not hires (ghost postings, backfills, multi-hire reqs), base pay is
   not total comp (equity/bonus/benefits add roughly 20-50% at these
   companies), and posted bands are ranges not offers. Treat the output as
   a hiring-intensity index comparable across time and companies, not as a
   payroll forecast.
"""
import csv
import glob
import gzip
import json
import os
import re
import statistics
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
sys.path.insert(0, HERE)
from text_features import clean_text, seniority_level  # noqa: E402
from earnings import (CIKS, quarterly_revenue, quarterly_cash,  # noqa: E402
                      quarterly_opex, quarterly_operating_income)

# "$150,000 - $200,000" / "$150,000—$200,000 USD"
SALARY_RE = re.compile(
    r"\$\s?(\d{2,3}(?:,\d{3})|\d{5,6})(?:\.\d+)?\s*(?:-|–|—|to)\s*"
    r"\$?\s?(\d{2,3}(?:,\d{3})|\d{5,6})(?:\.\d+)?")
PLAUSIBLE = (30_000, 900_000)


def _num(s):
    return float(str(s).replace(",", ""))


def structured_range(job):
    """min/max from Greenhouse pay-transparency metadata, if present."""
    for m in job.get("metadata") or []:
        name = (m.get("name") or "").lower()
        val = m.get("value")
        if "pay" in name and isinstance(val, dict) and val.get("min_value"):
            try:
                lo, hi = float(val["min_value"]), float(val["max_value"])
            except (TypeError, ValueError):
                continue
            if (val.get("unit") or "USD").upper() != "USD":
                continue
            if PLAUSIBLE[0] <= lo <= PLAUSIBLE[1] and hi >= lo:
                return lo, hi
    return None


def text_range(text):
    """Widest plausible annual range mentioned in the description."""
    best = None
    for m in SALARY_RE.finditer(text):
        try:
            lo, hi = _num(m.group(1)), _num(m.group(2))
        except ValueError:
            continue
        if PLAUSIBLE[0] <= lo <= PLAUSIBLE[1] and lo <= hi <= PLAUSIBLE[1]:
            if best is None or (hi - lo) > (best[1] - best[0]):
                best = (lo, hi)
    return best


def posted_pay(day_dir):
    """{ticker: [(title, lo, hi, source)]} for one daily capture."""
    out = defaultdict(list)
    for path in sorted(glob.glob(os.path.join(day_dir, "*.json.gz"))):
        ticker = os.path.basename(path).split(".")[0]
        d = json.loads(gzip.open(path, "rt").read())
        for j in d.get("jobs", []):
            if not isinstance(j, dict):
                continue
            title = j.get("title") or j.get("name") or ""
            rng, src = structured_range(j), "structured"
            if not rng:
                body = " ".join(str(j.get(k) or "") for k in
                                ("description", "content", "basic_qualifications",
                                 "preferred_qualifications"))
                rng, src = text_range(clean_text(body)), "text"
            if rng:
                out[ticker].append((title, rng[0], rng[1], src))
    return out


def h1b_wages():
    """{ticker: {year: [wages]}} from the LCA panel (certified filings only)."""
    path = os.path.join(DATA, "h1b", "lca_universe.csv")
    if not os.path.exists(path):
        return {}
    out = defaultdict(lambda: defaultdict(list))
    with open(path) as f:
        for row in csv.DictReader(f):
            # newer DOL files title-case the status ("Certified"), older shout it
            status = (row["case_status"] or "").upper()
            if not row["base_wage_annual"] or not status.startswith("CERTIFIED"):
                continue
            d = row["received_date"]
            if len(d) < 4 or not d[:4].isdigit():
                continue
            try:
                w = float(row["base_wage_annual"])
            except ValueError:
                continue
            if PLAUSIBLE[0] <= w <= PLAUSIBLE[1]:
                out[row["ticker"]][int(d[:4])].append(w)
    return out


def ttm(series, as_of=None):
    """Sum of the last four quarterly values."""
    keys = sorted(series)
    if as_of:
        keys = [k for k in keys if k <= as_of]
    return sum(series[k] for k in keys[-4:]) if len(keys) >= 4 else None


def main():
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        print("no live captures yet")
        return
    day = days[-1]
    pay = posted_pay(day)

    print(f"=== posted pay bands ({os.path.basename(day)}) ===")
    hdr = (f"{'tkr':<6}{'n':>5}{'src':>7}{'median mid':>12}{'p25':>10}{'p75':>10}"
           f"{'band w':>8}{'jr mid':>10}{'sr mid':>10}")
    print(hdr)
    print("-" * len(hdr))
    med_pay = {}
    for ticker, rows in sorted(pay.items()):
        if len(rows) < 15:
            continue
        mids = [(lo + hi) / 2 for _, lo, hi, _ in rows]
        widths = [(hi - lo) / ((lo + hi) / 2) for _, lo, hi, _ in rows]
        struct = sum(1 for r in rows if r[3] == "structured") / len(rows)
        jr = [(lo + hi) / 2 for t, lo, hi, _ in rows if seniority_level(t) <= 1]
        sr = [(lo + hi) / 2 for t, lo, hi, _ in rows if seniority_level(t) >= 3]
        med_pay[ticker] = statistics.median(mids)
        print(f"{ticker:<6}{len(rows):>5}{struct:>6.0%}"
              f"{statistics.median(mids):>12,.0f}"
              f"{statistics.quantiles(mids, n=4)[0]:>10,.0f}"
              f"{statistics.quantiles(mids, n=4)[2]:>10,.0f}"
              f"{statistics.mean(widths):>8.1%}"
              f"{statistics.median(jr) if jr else 0:>10,.0f}"
              f"{statistics.median(sr) if sr else 0:>10,.0f}")

    print("\n=== H-1B median offered wage by year (certified) ===")
    h = h1b_wages()
    years = sorted({y for t in h for y in h[t]})[-7:]
    print(f"{'tkr':<7}" + "".join(f"{y:>9}" for y in years) + f"{'  5y chg':>9}")
    for ticker in sorted(h):
        cells, vals = "", {}
        for y in years:
            ws = h[ticker].get(y, [])
            if len(ws) >= 20:
                vals[y] = statistics.median(ws)
                cells += f"{vals[y]/1000:>8.0f}k"
            else:
                cells += f"{'-':>9}"
        chg = ""
        if len(vals) >= 2:
            ks = sorted(vals)
            chg = f"{vals[ks[-1]]/vals[ks[0]]-1:>8.0%}"
        print(f"{ticker:<7}{cells}{chg}")

    print("\n=== implied payroll commitment (openings x median posted pay) ===")
    print("    hiring intensity index — see module docstring for caveats")
    hdr2 = (f"{'tkr':<6}{'openings':>9}{'med pay':>10}{'implied $':>12}"
            f"{'% rev TTM':>11}{'% opex TTM':>11}{'% cash':>9}{'op margin':>10}")
    print(hdr2)
    print("-" * len(hdr2))
    def pct(num, den):
        return f"{num/den:>10.1%}" if den else f"{'-':>10}"

    for ticker in sorted(med_pay):
        if ticker not in CIKS:
            continue
        path = os.path.join(day, f"{ticker}.json.gz")
        cap = json.loads(gzip.open(path, "rt").read())
        total = cap.get("total")
        if not total:
            continue
        implied = total * med_pay[ticker]
        try:
            rev_ttm = ttm(quarterly_revenue(ticker))
            opex_ttm = ttm(quarterly_opex(ticker))
            cash = quarterly_cash(ticker)
            cash_v = cash[sorted(cash)[-1]] if cash else None
            op_ttm = ttm(quarterly_operating_income(ticker))
            margin = op_ttm / rev_ttm if op_ttm and rev_ttm else None
        except Exception as e:
            print(f"{ticker:<6} fundamentals unavailable ({str(e)[:40]})")
            continue
        flag = " *capped" if cap.get("hits_capped") else ""
        print(f"{ticker:<6}{total:>9,}{med_pay[ticker]:>10,.0f}"
              f"{implied/1e9:>11.2f}B"
              + pct(implied, rev_ttm) + pct(implied, opex_ttm)
              + pct(implied, cash_v)
              + (f"{margin:>10.1%}" if margin is not None else f"{'-':>10}")
              + flag)


if __name__ == "__main__":
    sys.exit(main())
