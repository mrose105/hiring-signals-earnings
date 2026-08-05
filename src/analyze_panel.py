"""Cross-company panel: hiring growth vs forward revenue growth and
operating-margin change, pooled with per-company demeaning (fixed effects).

Handles off-calendar fiscal years (e.g. GitLab's Jan-end quarters) by assigning
each hiring month to the company's actual EDGAR fiscal quarter windows.
"""
import csv
import os
import statistics
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from earnings import quarterly_revenue, quarterly_operating_income  # noqa: E402

DATA = os.path.join(HERE, "..", "data")


def _discover():
    """Every harvested series in data/ that we also have a CIK for."""
    import glob
    from earnings import CIKS
    files = {"AMZN": ("amazon_hiring_monthly.csv", "hits")}
    for path in sorted(glob.glob(os.path.join(DATA, "*_hiring_monthly.csv"))):
        ticker = os.path.basename(path).split("_")[0]
        if ticker in CIKS and ticker not in files:
            files[ticker] = (os.path.basename(path), "openings")
    return files


FILES = _discover()
AMZN_CAP = 10000


def load_monthly(ticker):
    fname, col = FILES[ticker]
    path = os.path.join(DATA, fname)
    if not os.path.exists(path):
        return {}
    out = {}
    for row in csv.DictReader(open(path)):
        try:
            out[row["month"]] = float(row[col])
        except (ValueError, KeyError):
            continue
    return out


def to_fiscal_quarters(monthly, quarter_ends):
    """Mean of the 3 hiring months ending at each fiscal quarter-end month."""
    def _ym(d):
        return d.year * 12 + d.month - 1

    out = {}
    for q_end in quarter_ends:
        e = date(*map(int, q_end.split("-")))
        vals = [v for m, v in monthly.items()
                if 0 <= _ym(e) - (int(m[:4]) * 12 + int(m[4:6]) - 1) <= 2]
        if vals:
            out[q_end] = statistics.mean(vals)
    return out


def yoy(series):
    out = {}
    for k in sorted(series):
        e = date(*map(int, k.split("-")))
        # prior-year quarter end: same fiscal position, allow a few days drift
        prior = [p for p in series
                 if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
        if prior and series[prior[0]]:
            out[k] = series[k] / series[prior[0]] - 1.0
    return out


def pearson(xs, ys):
    n = len(xs)
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = (sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys)) ** 0.5
    return num / den if den else float("nan")


def demean(pairs_by_co):
    """Subtract each company's own mean from both variables (fixed effects)."""
    xs, ys = [], []
    for co, pairs in pairs_by_co.items():
        if len(pairs) < 3:
            continue
        mx = statistics.mean(p[0] for p in pairs)
        my = statistics.mean(p[1] for p in pairs)
        xs += [p[0] - mx for p in pairs]
        ys += [p[1] - my for p in pairs]
    return xs, ys


def main():
    panel = {}  # ticker -> (h_yoy, rev_yoy, margin_chg, all fiscal quarters)
    for ticker in FILES:
        monthly = load_monthly(ticker)
        if not monthly:
            print(f"{ticker}: no hiring data, skipped")
            continue
        rev = quarterly_revenue(ticker)
        op = quarterly_operating_income(ticker)
        hiring_q = to_fiscal_quarters(monthly, list(rev))
        if ticker == "AMZN":  # values pinned at the 10k cap are censored (~2024+)
            hiring_q = {q: v for q, v in hiring_q.items()
                        if not (AMZN_CAP - 50 <= v <= AMZN_CAP + 50)}
        margin = {q: op[q] / rev[q] for q in op if q in rev and rev[q]}
        h_yoy, r_yoy = yoy(hiring_q), yoy(rev)
        m_chg = {}
        for q in margin:
            e = date(*map(int, q.split("-")))
            prior = [p for p in margin
                     if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
            if prior:
                m_chg[q] = margin[q] - margin[prior[0]]
        panel[ticker] = (h_yoy, r_yoy, m_chg, sorted(r_yoy))
        usable = sorted(set(h_yoy) & set(r_yoy))
        print(f"{ticker}: {len(usable)} usable quarters "
              f"({usable[0][:7]} .. {usable[-1][:7]})" if usable
              else f"{ticker}: no overlapping quarters")

    for target_name, target_idx in (("revenue YoY", 1), ("margin change", 2)):
        print(f"\npooled fixed-effects correlation: hiring YoY (t) vs {target_name} (t+k)")
        for k in range(0, 4):
            pairs_by_co = {}
            for ticker, (h_yoy, r_yoy, m_chg, all_q) in panel.items():
                tgt = (h_yoy, r_yoy, m_chg)[target_idx]
                pairs = []
                for q in h_yoy:
                    if q not in all_q:
                        continue
                    i = all_q.index(q) + k
                    if i < len(all_q) and all_q[i] in tgt:
                        pairs.append((h_yoy[q], tgt[all_q[i]]))
                pairs_by_co[ticker] = pairs
            xs, ys = demean(pairs_by_co)
            if len(xs) >= 10:
                print(f"  k={k}: r = {pearson(xs, ys):+.3f}  (n={len(xs)}, "
                      f"cos={sum(1 for p in pairs_by_co.values() if len(p) >= 3)})")


if __name__ == "__main__":
    main()
