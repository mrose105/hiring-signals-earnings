# jobsignal

**Do hiring signals predict earnings?** Job-posting volume, role mix, description
language and offered wages, tested against SEC fundamentals for large-cap tech.

Nine hypotheses tested so far. Eight are null or retracted. One survives.

> **Result:** posting *counts* carry no usable signal — but posting *prices* do.
> Median offered wage growth predicts operating-margin change four quarters
> ahead. Derived on 8 mega-caps, then **replicated out-of-sample on 29
> companies that played no part in forming it** (r = +0.141, p = 0.035).
> Full panel: 37 companies, 553 quarters, Spearman ρ = +0.168, p = 0.002.
> Every other lag is null. The effect is real, replicated, and small —
> about 3% of variance.

Full write-up and every number: **[`RESEARCH_PLAN.md`](RESEARCH_PLAN.md)**.

## The ledger

| Signal → target | r | n | p | Verdict |
|---|---|---|---|---|
| H-1B wage growth → margin, 4 qtrs out | +0.106 (ρ +0.168) | 553 | 0.011 | **Replicates out-of-sample** |
| Seniority up-levelling → margin, 1 qtr | +0.425 | 34 | 0.033 | Fails correction |
| Posting text (LM tone, breadth) → margin | ±0.5–0.8 | 17 | <0.05 | Exploratory only |
| Hiring growth → margin, 3 qtrs out | −0.257 | 70 | — | Directional |
| Hiring growth → post-earnings return | — | 71 | 0.922 | **Retracted** |
| Hiring growth → revenue growth | +0.056 | 71 | — | Null |
| Sales-vs-eng mix → revenue growth | −0.046 | 35 | — | Null |
| H-1B filing volume → revenue / margin | ≤0.08 | 266 | — | Null |

**Standing rule** (adopted after the retraction): no directional claim without a
permutation p-value and a multiple-testing correction for the lags scanned.
Medians in a clustered sample are not evidence.

## Data

Everything is free. No vendor feed, no paid API.

| Source | What it gives | Note |
|---|---|---|
| Wayback Machine snapshots of career-site **JSON APIs** | historical posting counts, titles | archived careers *pages* are JS shells and useless; archived API *responses* are complete |
| Greenhouse / Lever / Workday / Eightfold live APIs | daily postings, descriptions, pay bands | 12 companies on cron |
| DOL H-1B LCA disclosure files | real offered wages, FY2017– | the only deep free wage history |
| SEC XBRL API | revenue, operating income, opex, cash | `data/sec_company_tickers.json` maps ticker → CIK |
| Loughran-McDonald dictionary | finance-specific sentiment | general sentiment mislabels "liability", "aggressive" |

Not used: LinkedIn (ToS-hostile, no history) and Meta (robots.txt prohibits
automated collection — covered via H-1B instead). Tesla is blocked by Akamai for
both curl and headless Chrome; its 42 months of history stand but do not extend.

## Layout

```
universe.yaml               company → collection route + endpoint
RESEARCH_PLAN.md            hypotheses, results, caveats, method notes

src/
  collect_live.py           daily scraper: greenhouse, lever, workday,
                            eightfold, amazon, msft-pcsx, google-html
  collect_browser.js        playwright fallback for bot-protected sites (AAPL)
  wayback_harvest.py        generic archived-API backfill → monthly series
  pilot_amazon_series.py    Amazon-specific Wayback backfill
  fetch_amzn_texts.py       archived Amazon posting text (NLP corpus)
  fetch_gh_titles.py        archived Greenhouse titles (role mix / seniority)
  h1b_ingest.py             DOL LCA xlsx → tidy per-company wage panel
  earnings.py               SEC fundamentals + balance sheet

  text_features.py          Loughran-McDonald tone + scope (seniority, span,
                            breadth, years-of-experience)
  salary_features.py        posted pay bands, H-1B wages, implied payroll
  rolemix.py                go-to-market vs engineering share
  nlp_features.py           lexicon features over posting text

  analyze_panel.py          pooled fixed-effects lead/lag (auto-discovers series)
  analyze_salary_scope.py   wage + seniority tests, with correction and
                            leave-one-out built in
  analyze_h1b.py            H-1B volume tests
  event_study.py            post-earnings abnormal returns, beta-hedged
  report.py                 full numeric dump of every panel

data/
  *_hiring_monthly.csv      derived series (committed — slow to rebuild)
  *_titles_monthly.jsonl    archived titles for role mix
  h1b/lca_universe.csv      filtered wage panel (raw xlsx gitignored)
  live/                     daily captures (gitignored, regenerates)
```

## Running

```bash
python3 src/collect_live.py          # one daily capture (cron: 07:30)
node    src/collect_browser.js       # bot-protected sites

python3 src/report.py                # every number behind every claim
python3 src/analyze_salary_scope.py  # the surviving finding + robustness
python3 src/analyze_panel.py         # hiring vs revenue/margin panel
python3 src/event_study.py           # post-earnings returns (HEDGE=SPY|QQQ)
```

Standard library only, except `playwright-core` for the browser collector and
`openpyxl` for the DOL spreadsheets.

Set a contact address before running anything that hits SEC or archive.org —
both ask automated clients to identify themselves, and unidentified traffic
gets rate-limited:

```bash
export JOBSIGNAL_CONTACT="you@example.com"
```

## Caveats

Open postings are not hires. Posted bands are not offers, and base pay is not
total compensation. H-1B filings skew technical and US-based. Amazon's API caps
its reported total at 10,000, so those months are censored and excluded. None of
this is a trading recommendation.
