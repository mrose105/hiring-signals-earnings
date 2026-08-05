"""Lexicon NLP features over job-description text.

Historical: monthly Amazon series from data/amzn_snapshot_texts.jsonl
(~10 full postings per month, 2018-2026) -> quarterly features vs forward
fundamentals. Also prints a cross-company snapshot from today's live captures.

Features per document, averaged per period:
  urgency      hiring-pressure language ("immediately", "fast-paced", ...)
  growth_lang  expansion language ("new team", "rapidly growing", ...)
  yoe          minimum years-of-experience demanded (requirement inflation)
  ai_share     fraction of postings mentioning AI/ML
  desc_len     description length (chars)
"""
import glob
import gzip
import json
import os
import re
import statistics
import sys
from collections import defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
sys.path.insert(0, HERE)
from analyze_panel import pearson, yoy  # noqa: E402
from earnings import quarterly_revenue, quarterly_operating_income  # noqa: E402

URGENCY = re.compile(
    r"\b(immediately|urgent|fast-paced|hit the ground running|asap|"
    r"high[- ]velocity|move fast|tight deadlines?)\b", re.I)
GROWTH = re.compile(
    r"\b(new team|founding|rapidly (?:growing|expanding)|hyper-?growth|"
    r"scaling|expansion|greenfield|ground floor)\b", re.I)
AI = re.compile(r"\b(machine learning|artificial intelligence|\bML\b|GenAI|"
                r"generative AI|LLMs?|deep learning)\b", re.I)
YOE = re.compile(r"(\d{1,2})\+?\s*(?:or more\s*)?years?", re.I)


def _text(job):
    import html
    raw = " ".join(str(job.get(k) or "") for k in
                   ("description", "basic_qualifications",
                    "preferred_qualifications", "title", "content"))
    return re.sub(r"<[^>]+>", " ", html.unescape(raw))


def doc_features(text):
    words = max(len(text.split()), 1)
    yoes = [int(m) for m in YOE.findall(text) if 0 < int(m) <= 20]
    return {
        "urgency": len(URGENCY.findall(text)) / words * 1000,
        "growth_lang": len(GROWTH.findall(text)) / words * 1000,
        "ai": 1.0 if AI.search(text) else 0.0,
        "yoe": min(yoes) if yoes else None,
        "desc_len": len(text),
    }


def amazon_monthly():
    out = {}
    path = os.path.join(DATA, "amzn_snapshot_texts.jsonl")
    for line in open(path):
        rec = json.loads(line)
        feats = [doc_features(_text(j)) for j in rec["jobs"]]
        if not feats:
            continue
        month = rec["month"]
        out[month] = {
            "urgency": statistics.mean(f["urgency"] for f in feats),
            "growth_lang": statistics.mean(f["growth_lang"] for f in feats),
            "ai_share": statistics.mean(f["ai"] for f in feats),
            "yoe": statistics.mean(f["yoe"] for f in feats if f["yoe"] is not None)
                   if any(f["yoe"] is not None for f in feats) else None,
            "desc_len": statistics.mean(f["desc_len"] for f in feats),
        }
    return dict(sorted(out.items()))


def quarterly(series):  # {'YYYYMM': val} -> {'YYYY-MM-DD' calendar qtr end: mean}
    from collections import defaultdict
    by_q = defaultdict(list)
    for m, v in series.items():
        if v is None:
            continue
        y, mo = int(m[:4]), int(m[4:6])
        qm = ((mo - 1) // 3) * 3 + 3
        by_q[f"{y}-{qm:02d}-{[31,30,30,31][qm//3-1]}"].append(v)
    return {q: statistics.mean(v) for q, v in sorted(by_q.items())}


def live_snapshot():
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        return
    print(f"\ncross-company NLP snapshot ({os.path.basename(days[-1])}):")
    print(f"{'ticker':<8}{'docs':>6}{'urgency':>9}{'growth':>8}{'ai_share':>9}{'yoe':>6}")
    for path in sorted(glob.glob(os.path.join(days[-1], "*.json.gz"))):
        ticker = os.path.basename(path).split(".")[0]
        d = json.loads(gzip.open(path, "rt").read())
        docs = []
        for j in d.get("jobs", [])[:500]:
            t = _text(j) if isinstance(j, dict) else str(j)
            if len(t) > 200:
                docs.append(doc_features(t))
        if len(docs) < 20:
            continue
        yoes = [f["yoe"] for f in docs if f["yoe"] is not None]
        yoe_s = f"{statistics.mean(yoes):>6.1f}" if yoes else "     -"
        print(f"{ticker:<8}{len(docs):>6}"
              f"{statistics.mean(f['urgency'] for f in docs):>9.2f}"
              f"{statistics.mean(f['growth_lang'] for f in docs):>8.2f}"
              f"{statistics.mean(f['ai'] for f in docs):>9.1%}" + yoe_s)


def lm_tone_history():
    """Loughran-McDonald tone on Amazon's archived postings vs fundamentals.

    Single company, ~10 postings/month — exploratory only. Reported with a
    permutation p-value so the weakness is visible rather than implied.
    """
    from text_features import features as tf_features
    from analyze_salary_scope import margin_change, permutation_p
    from analyze_panel import demean

    monthly = defaultdict(list)
    for line in open(os.path.join(DATA, "amzn_snapshot_texts.jsonl")):
        rec = json.loads(line)
        for j in rec["jobs"]:
            monthly[rec["month"]].append(tf_features(j.get("title", ""), _text(j)))
    feats = {m: {k: statistics.mean(r[k] for r in rows if r.get(k) is not None)
                 for k in ("lm_negative", "lm_positive", "lm_uncertainty",
                           "lm_constraining", "urgency", "breadth")}
             for m, rows in monthly.items() if rows}

    tgt, _ = margin_change("AMZN")
    qs = sorted(tgt)
    n_feats, n_lags = 6, 4
    print(f"\n=== Loughran-McDonald tone (AMZN, {len(feats)} months) vs "
          f"forward margin change ===")
    print("    single company, ~10 docs/month — EXPLORATORY, not evidence.")
    print(f"    p-values below are optimistic: the lag is chosen by best |r|,")
    print(f"    so each line is the max of {n_lags} tries. Across "
          f"{n_feats} features x {n_lags} lags the honest")
    print(f"    threshold is p < {0.05/(n_feats*n_lags):.4f}.")
    for feat in ("lm_negative", "lm_positive", "lm_uncertainty",
                 "lm_constraining", "urgency", "breadth"):
        fq = quarterly({m: v[feat] for m, v in feats.items()})
        chg = yoy(fq)
        best = None
        for k in range(4):
            pairs = []
            for q, v in chg.items():
                later = [i for i, x in enumerate(qs) if x >= q]
                if later and later[0] + k < len(qs):
                    pairs.append((v, tgt[qs[later[0] + k]]))
            if len(pairs) >= 10:
                r = pearson([a for a, _ in pairs], [b for _, b in pairs])
                if best is None or abs(r) > abs(best[1]):
                    best = (k, r, {"AMZN": pairs})
        if best:
            k, r, pbc = best
            p = permutation_p(pbc, r, iters=3000)
            print(f"  {feat:<16} best k={k}  r={r:+.3f}  p={p:.3f}"
                  f"{'  (p<0.05, uncorrected)' if p < 0.05 else ''}")


def main():
    monthly = amazon_monthly()
    print(f"amazon text months: {len(monthly)}")
    rev = quarterly_revenue("AMZN")
    op = quarterly_operating_income("AMZN")
    margin = {q: op[q] / rev[q] for q in op if q in rev and rev[q]}
    m_chg = {}
    for q in margin:
        e = date(*map(int, q.split("-")))
        prior = [p for p in margin
                 if abs((e - date(*map(int, p.split("-")))).days - 365) <= 8]
        if prior:
            m_chg[q] = margin[q] - margin[prior[0]]
    r_yoy = yoy(rev)
    all_q = sorted(r_yoy)

    for feat in ("urgency", "growth_lang", "ai_share", "yoe", "desc_len"):
        fq = quarterly({m: v[feat] for m, v in monthly.items()})
        f_chg = yoy(fq)
        for tname, tgt in (("rev YoY", r_yoy), ("margin chg", m_chg)):
            row = []
            for k in range(0, 4):
                pairs = []
                for q in f_chg:
                    if q not in all_q:
                        continue
                    i = all_q.index(q) + k
                    if i < len(all_q) and all_q[i] in tgt:
                        pairs.append((f_chg[q], tgt[all_q[i]]))
                if len(pairs) >= 10:
                    row.append(f"k={k}: {pearson([a for a,_ in pairs],[b for _,b in pairs]):+.2f}")
            if row:
                print(f"  {feat:<12} vs {tname:<10} " + "  ".join(row)
                      + f"  (n={len(pairs)})")

    live_snapshot()


if __name__ == "__main__":
    main()
