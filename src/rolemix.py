"""Role-mix features from job titles: go-to-market (sales/marketing/CS) vs
engineering share. Sales-hiring acceleration is the classic revenue lead.

Historical: GTLB/DDOG monthly title lists (Wayback), AMZN monthly text sample.
Live: today's captures across the universe. Tests GTM-share change vs forward
revenue growth, pooled with fixed effects.
"""
import glob
import gzip
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
sys.path.insert(0, HERE)
from analyze_panel import pearson, demean, yoy, to_fiscal_quarters  # noqa: E402
from earnings import quarterly_revenue  # noqa: E402

GTM = re.compile(r"\b(sales|account (?:executive|manager)|business development"
                 r"|customer success|marketing|partner|revenue|renewal"
                 r"|solutions? (?:architect|engineer)|pre-?sales|field cto"
                 r"|demand gen|growth marketing|gtm)\b", re.I)
ENG = re.compile(r"\b(engineer|developer|scientist|research|infrastructure"
                 r"|security|sre|site reliability|backend|frontend|full.?stack"
                 r"|data (?:engineer|scientist)|machine learning|devops"
                 r"|software|systems|platform|database|kernel)\b", re.I)


def classify(title):
    t = str(title)
    if GTM.search(t):
        return "gtm"
    if ENG.search(t):
        return "eng"
    return "other"


def gtm_share(titles):
    counts = {"gtm": 0, "eng": 0, "other": 0}
    for t in titles:
        counts[classify(t)] += 1
    denom = counts["gtm"] + counts["eng"]
    return counts["gtm"] / denom if denom >= 10 else None


def monthly_titles(ticker):
    """{month: [titles]} from whichever historical store exists."""
    out = {}
    p = os.path.join(DATA, f"{ticker}_titles_monthly.jsonl")
    if os.path.exists(p):
        for line in open(p):
            rec = json.loads(line)
            out[rec["month"]] = rec["titles"]
    elif ticker == "AMZN":
        p = os.path.join(DATA, "amzn_snapshot_texts.jsonl")
        for line in open(p):
            rec = json.loads(line)
            out[rec["month"]] = [j.get("title", "") for j in rec["jobs"]]
    return out


def live_mix():
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        return
    print(f"\nlive role mix ({os.path.basename(days[-1])}), gtm share of gtm+eng:")
    for path in sorted(glob.glob(os.path.join(days[-1], "*.json.gz"))):
        ticker = os.path.basename(path).split(".")[0]
        d = json.loads(gzip.open(path, "rt").read())
        titles = []
        for j in d.get("jobs", []):
            if isinstance(j, dict):
                titles.append(j.get("title") or j.get("name")
                              or j.get("postingTitle") or j.get("slug") or "")
        share = gtm_share(titles)
        if share is not None:
            print(f"  {ticker:<6} {share:>6.1%}  (n={len(titles)})")


def main():
    from earnings import CIKS
    tickers = sorted({os.path.basename(p).split("_")[0]
                      for p in glob.glob(os.path.join(DATA, "*_titles_monthly.jsonl"))
                      if os.path.basename(p).split("_")[0] in CIKS} | {"AMZN"})
    pairs_by_co_k = {k: {} for k in range(4)}
    for ticker in tickers:
        months = monthly_titles(ticker)
        shares = {m: s for m in months if (s := gtm_share(months[m])) is not None}
        if len(shares) < 6:
            print(f"{ticker}: only {len(shares)} usable months, skipped")
            continue
        rev = quarterly_revenue(ticker)
        share_q = to_fiscal_quarters(shares, list(rev))
        # change in GTM share vs prior year (percentage points)
        s_chg = {}
        for q in share_q:
            from datetime import date
            e = date(*map(int, q.split("-")))
            prior = [p for p in share_q
                     if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
            if prior:
                s_chg[q] = share_q[q] - share_q[prior[0]]
        r_yoy = yoy(rev)
        all_q = sorted(r_yoy)
        usable = sorted(set(s_chg) & set(r_yoy))
        print(f"{ticker}: {len(shares)} months, {len(usable)} usable quarters, "
              f"share range {min(share_q.values()):.1%}-{max(share_q.values()):.1%}")
        for k in range(4):
            pairs = []
            for q in s_chg:
                if q not in all_q:
                    continue
                i = all_q.index(q) + k
                if i < len(all_q):
                    pairs.append((s_chg[q], r_yoy[all_q[i]]))
            if pairs:
                pairs_by_co_k[k][ticker] = pairs

    print("\npooled fixed-effects: GTM-share change (t) vs revenue YoY (t+k)")
    for k in range(4):
        xs, ys = demean(pairs_by_co_k[k])
        if len(xs) >= 8:
            print(f"  k={k}: r = {pearson(xs, ys):+.3f}  (n={len(xs)})")

    live_mix()


if __name__ == "__main__":
    main()
