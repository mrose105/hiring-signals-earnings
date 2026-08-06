"""Event study: does posting growth predict abnormal stock returns around
subsequent earnings announcements?

- Announcement dates: SEC submissions API, 8-K filings with item 2.02
  (results of operations) — free and point-in-time.
- Prices: Stooq daily CSVs (split-adjusted), market-adjusted with SPY.
- Signal: fiscal-quarter hiring YoY from the Wayback/daily series
  (same construction as analyze_panel).

For a quarter-end E with hiring signal, we measure abnormal returns around the
announcements of quarters E+1 and E+2 — where the margin effect showed up.
"""
import csv
import io
import json
import os
import statistics
import sys
import urllib.request
from datetime import date, timedelta

# Polite-scraping contact. Set JOBSIGNAL_CONTACT to a real address;
# SEC and archive.org both ask that automated clients identify themselves.
_CONTACT = "jobsignal-research (" + os.environ.get(
    "JOBSIGNAL_CONTACT", "contact-unset") + ")"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from analyze_panel import FILES, load_monthly, to_fiscal_quarters, yoy, AMZN_CAP  # noqa: E402
from earnings import quarterly_revenue, CIKS  # noqa: E402

UA = {"User-Agent": _CONTACT}
CACHE = os.path.join(HERE, "..", "data", "cache")
os.makedirs(CACHE, exist_ok=True)


def _get_cached(name, url):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        return open(path, "rb").read()
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=90).read()
    open(path, "wb").write(raw)
    return raw


def announcement_dates(ticker):
    """All 8-K item 2.02 filing dates, oldest to newest."""
    cik = CIKS[ticker]
    sub = json.loads(_get_cached(f"sub_{ticker}.json",
                                 f"https://data.sec.gov/submissions/CIK{cik}.json"))
    blocks = [sub["filings"]["recent"]]
    for extra in sub["filings"].get("files", []):
        blocks.append(json.loads(_get_cached(
            extra["name"], f"https://data.sec.gov/submissions/{extra['name']}")))
    dates = []
    for b in blocks:
        for form, fdate, items in zip(b["form"], b["filingDate"],
                                      b.get("items", [""] * len(b["form"]))):
            if form == "8-K" and "2.02" in (items or ""):
                dates.append(fdate)
    return sorted(set(dates))


def prices(symbol):
    """Daily adjusted closes {date: px} via yfinance, cached per session."""
    path = os.path.join(CACHE, f"px_{symbol}.csv")
    if not os.path.exists(path):
        import yfinance as yf
        df = yf.download(symbol, start="2017-01-01", progress=False,
                         auto_adjust=True)["Close"]
        df.to_csv(path)
    out = {}
    for row in csv.DictReader(open(path)):
        vals = list(row.values())
        try:
            out[vals[0][:10]] = float(vals[1])
        except (ValueError, IndexError):
            continue
    return out


def rolling_beta(px, mkt, ann_date, window=120):
    """OLS beta of daily returns vs the hedge index over the window before D."""
    days = [t for t in sorted(px) if t < ann_date and t in mkt][-(window + 1):]
    if len(days) < 60:
        return 1.0
    rs = [px[b] / px[a] - 1 for a, b in zip(days, days[1:])]
    rm = [mkt[b] / mkt[a] - 1 for a, b in zip(days, days[1:])]
    mr, mm = statistics.mean(rs), statistics.mean(rm)
    cov = sum((a - mr) * (b - mm) for a, b in zip(rs, rm))
    var = sum((b - mm) ** 2 for b in rm)
    return cov / var if var else 1.0


def abnormal_return(px, mkt, ann_date, days, beta=None):
    """Close(D-1) -> Close(D+days) return minus beta * hedge-index return."""
    trading = sorted(px)
    before = [t for t in trading if t < ann_date]
    after = [t for t in trading if t >= ann_date]
    if not before or len(after) <= days:
        return None
    t_in, t_out = before[-1], after[days]
    if t_in not in mkt or t_out not in mkt:
        return None
    if beta is None:
        beta = rolling_beta(px, mkt, ann_date)
    r = px[t_out] / px[t_in] - 1.0
    rm = mkt[t_out] / mkt[t_in] - 1.0
    return r - beta * rm


def main():
    # hedge with QQQ + rolling beta: these are all high-beta growth names, and
    # raw SPY-adjustment leaves the growth-factor exposure in the residual
    hedge = os.environ.get("HEDGE", "QQQ")
    spy = prices(hedge)
    horizon_days = 5
    print(f"hedge index: {hedge} (rolling 120d beta)")
    events = {1: [], 2: []}  # announcement of quarter E+1, E+2
    for ticker in FILES:
        monthly = load_monthly(ticker)
        if not monthly:
            continue
        rev = quarterly_revenue(ticker)
        hiring_q = to_fiscal_quarters(monthly, list(rev))
        if ticker == "AMZN":
            hiring_q = {q: v for q, v in hiring_q.items()
                        if not (AMZN_CAP - 50 <= v <= AMZN_CAP + 50)}
        h_yoy = yoy(hiring_q)
        anns = announcement_dates(ticker)
        px = prices(ticker)
        all_q = sorted(rev)
        for q, sig in h_yoy.items():
            if q not in all_q:
                continue
            qi = all_q.index(q)
            for k in (1, 2):
                if qi + k >= len(all_q):
                    continue
                target_q = all_q[qi + k]
                # first announcement within 75 days after that quarter's end
                cand = [a for a in anns if target_q < a <=
                        (date(*map(int, target_q.split("-")))
                         + timedelta(days=75)).isoformat()]
                if not cand:
                    continue
                ar = abnormal_return(px, spy, cand[0], horizon_days)
                if ar is not None:
                    events[k].append((ticker, q, sig, cand[0], ar))

    for k in (1, 2):
        ev = events[k]
        cuts = [ar for _, _, s, _, ar in ev if s < 0]
        grow = [ar for _, _, s, _, ar in ev if s >= 0]
        print(f"\nannouncement of quarter t+{k}  (5-day beta-hedged abnormal return)")
        print(f"  events: {len(ev)}  (hiring cuts: {len(cuts)}, growth: {len(grow)})")
        if cuts:
            print(f"  after hiring CUTS:   mean {statistics.mean(cuts):+.2%}"
                  f"  median {statistics.median(cuts):+.2%}")
        if grow:
            print(f"  after hiring GROWTH: mean {statistics.mean(grow):+.2%}"
                  f"  median {statistics.median(grow):+.2%}")
        if cuts and grow:
            obs = statistics.mean(cuts) - statistics.mean(grow)
            print(f"  spread (cuts - growth): {obs:+.2%}")
            # permutation test: how often does random relabeling beat |obs|?
            import random
            pool, n_c = cuts + grow, len(cuts)
            rng = random.Random(0)
            hits = 0
            for _ in range(10000):
                rng.shuffle(pool)
                d = statistics.mean(pool[:n_c]) - statistics.mean(pool[n_c:])
                if abs(d) >= abs(obs):
                    hits += 1
            print(f"  permutation p-value: {hits / 10000:.3f}"
                  f"  ({'not ' if hits / 10000 > 0.05 else ''}significant at 5%)")


if __name__ == "__main__":
    main()
