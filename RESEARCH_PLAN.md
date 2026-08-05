# JobSignal — Job Postings as an Earnings Alpha Signal

## Hypothesis

Changes in a company's hiring behavior — posting volume, role mix, salary levels,
description language (urgency/sentiment) — lead reported fundamentals. A company
that accelerates hiring is planning for demand it can already see in its pipeline;
a company that quietly freezes postings sees weakness before it tells the street.
Test: do job-posting features predict quarterly revenue/EPS growth (and earnings
surprise / post-earnings drift) for top tech companies?

## What was verified on 2026-08-04

| Source | Status | Notes |
|---|---|---|
| Greenhouse public API (`boards-api.greenhouse.io/v1/boards/{co}/jobs`) | ✅ live | Full JSON: titles, locations, departments. Datadog, MongoDB, many mid-caps |
| Workday CXS API (`{co}.wd5.myworkdayjobs.com/wday/cxs/...`) | ✅ live | POST JSON. Nvidia, Adobe, Salesforce. Gives `total` count + postings |
| `amazon.jobs/en/search.json` | ✅ live | Full descriptions + qualifications. **`hits` capped at 10,000** (censoring) |
| Microsoft careers API | ❌ | Endpoint returned empty; needs browser-based collection |
| Wayback Machine — archived **JSON API responses** | ✅ | The key historical unlock. 2,556 clean Amazon snapshots 2018–2026 (~weekly); Greenhouse API snapshots 2019+; Netflix `/api/*` archived |
| Wayback Machine — archived careers **HTML pages** | ❌ | JS shells, no job data (verified: Netflix 2019, Datadog 2023) |
| SEC EDGAR XBRL (`data.sec.gov/api/xbrl/companyconcept`) | ✅ | Free full quarterly revenue history, verified vs reported AMZN numbers |
| Commercial (LinkUp, Revelio COSMOS, Lightcast, Coresignal) | 💰 | 4–6 figure enterprise pricing. TheirStack has a free tier (200 credits/mo) for prototyping |
| LinkedIn | ⚠️ avoid | ToS-hostile, aggressive anti-scraping, no history. Not worth it when career-site APIs are open |

### Additional free historical sources (not yet wired in)
- **DOL H-1B LCA disclosure files** — quarterly since ~2008, per-company job titles
  **and actual salaries**. Dense, free, no scraping. Best free salary time series.
- **WARN Act notices** — layoff pre-announcements by company/state. Negative signal.
- **Pay-transparency salary ranges** — CA/NY/CO/WA laws force salary bands in
  postings since ~2023; forward collection captures wage inflation/compression.
- **10-K headcount** — annual employee counts as a slow-moving cross-check.

## Architecture

```
Historical (backtest)                    Forward (live signal)
─────────────────────                    ─────────────────────
Wayback CDX → archived JSON APIs         Daily scrape of career-site APIs
H-1B LCA quarterly files                 (Greenhouse / Workday / custom JSON)
        │                                        │
        └──────────► feature panel ◄─────────────┘
             (company × quarter: volume, growth, role mix,
              salary stats, NLP features from descriptions)
                          │
              EDGAR quarterly fundamentals (+ estimates later)
                          │
             lead/lag regressions, event studies around earnings
```

## Features (per company × quarter)

1. **Volume**: open postings level, QoQ/YoY growth, posting velocity (new per week)
2. **Mix**: share by function (eng vs sales vs G&A vs recruiting) — sales-hiring
   acceleration is a classic revenue-leading indicator
3. **Salary**: posted band midpoints, dispersion (pay-transparency era + H-1B history)
4. **Text/NLP**: description sentiment, urgency terms ("immediate", "fast-paced"),
   requirement inflation (YoE asked), tech-stack mentions (e.g. AI-role share)
5. **Freshness**: age distribution of open postings (stale postings ≈ ghost jobs)

## Targets

- Revenue YoY / QoQ acceleration (EDGAR, free) — start here
- EPS surprise vs consensus (needs estimates data — later)
- Post-earnings announcement return (yfinance)

## Known pitfalls (design around these)

- **Look-ahead bias**: features for quarter t must use only snapshots taken ≤
  quarter end; earnings report ~4 weeks later. Timestamp everything.
- **Censoring**: amazon.jobs caps `hits` at 10k → treat as censored, use Tobit-style
  handling or country-filtered sub-series.
- **Ghost jobs**: companies keep evergreen postings open; velocity of *new* postings
  beats level of *open* postings.
- **Small N**: ~30 usable quarters × ~10 companies. Panel regressions with company
  fixed effects, not per-company curve fitting. Treat pilot correlations as
  directional, not tradeable.
- **Snapshot sparsity varies by company/era** — weight or interpolate accordingly.
- **Confounding**: hiring follows the same macro cycle as revenue. Control for
  sector-wide hiring (cross-company mean) to isolate idiosyncratic signal.

## Pilot results (2026-08-04)

Amazon 2018–2026: monthly open-postings series from 49 clean Wayback snapshots
(`src/pilot_amazon_series.py` → `data/amazon_hiring_monthly.csv`) joined to
EDGAR quarterly fundamentals (`src/analyze_pilot.py`). 11 usable quarters after
excluding 2024+ (fully censored at the 10k cap).

- Series captures the full cycle: 18k openings (2018) → 95k peak (Q2 2022) →
  4k trough (Q1 2023) → capped 10k+ (2024+).
- **Hiring YoY does NOT predict revenue YoY**: r ≈ −0.09 to −0.34 across 0–4
  quarter leads. Noise at n=11.
- **Hiring YoY strongly predicts operating-margin change, inverted**:
  r = −0.77 (same qtr), **−0.95 at 2-quarter lead**. The 2022 posting collapse
  front-ran 2023's margin expansion (+5.9pp) — and the +80% stock year — by
  two quarters.
- Caveats: n=11, one company, effectively one macro episode (boom→bust), so
  treat as hypothesis-refining, not confirmed. Revised hypothesis: **postings
  lead the cost/margin/EPS cycle, not the revenue cycle.** Test margins/EPS/
  post-earnings returns as primary targets across the panel.
- Cap workaround for forward collection: request facet counts or
  country-filtered sub-queries whose totals stay under 10k, then sum.

## Panel results (2026-08-05)

4-company panel (AMZN, NFLX, GTLB, DDOG — `src/analyze_panel.py`), 41 pooled
company-quarters, per-company demeaned (fixed effects), fiscal-calendar aware:

- **Revenue YoY: no relationship** (r ≈ +0.04 to −0.17 across 0–3 qtr leads).
  The pilot's null replicates across the panel.
- **Margin change: the inverse lead survives** — r = −0.27 (same qtr) to
  **−0.34 at 2-quarter lead** (n=40, naive p≈0.03). Much weaker than
  Amazon-only (−0.95) but sign-consistent across all four companies, same
  2-quarter peak lead. Overlapping quarters inflate significance; treat as
  "signal worth scaling", not proof.
- Working hypothesis stands: **posting growth inversely leads the margin
  cycle by ~2 quarters; it does not predict revenue.**

Next: more companies (browser-based collectors for MSFT/GOOGL/META/AAPL,
H-1B LCA panel back to 2008), then event-study vs post-earnings returns.

## Collector expansion + H-1B results (2026-08-05)

Universe now collects daily for 9 companies. Routes verified: MSFT via the new
Eightfold `api/pcsx/search` (careers site migrated; old gcsservices is dead),
GOOGL via server-rendered careers HTML, AAPL via playwright-core headless
Chrome (`src/collect_browser.js`). **META is not scraped** — robots.txt
prohibits automated collection; covered via H-1B + 10-K headcount instead.

H-1B LCA panel (`src/h1b_ingest.py` → 150,921 filings FY2017–FY2025,
9 tickers, `src/analyze_h1b.py`):

- **Null result.** Over the full 2017–2025 history, LCA filing-count YoY and
  median-wage YoY show ~zero correlation with forward revenue growth or
  margin change (|r| ≤ 0.08, n=266 pooled quarters).
- The 2021–2025 subsample alone showed the familiar negative margin lead
  (−0.14 at k=3) — meaning that pattern is **period-specific**, not stable.
- Caveat back onto the postings finding: the posting-based margin lead may
  itself be substantially one macro episode (2021 boom → 2022–23 bust).
  H-1B filings are also a structurally noisier proxy (lottery-timed, visa-cap
  constrained, immigration-policy sensitive).
- Still valuable: per-company median offered wages 2017–2025 as a feature
  input, and the only hiring series we have for META.

Next: role-mix and description NLP features from the daily captures (that's
where differentiation lives — total counts are close to priced/known), and
the post-earnings-return event study.

## Event study + NLP features (2026-08-05)

**Event study** (`src/event_study.py`; 8-K item 2.02 dates from SEC
submissions API, yfinance adjusted closes, 5-day abnormal return vs SPY;
40 events, 4 companies): **no tradeable edge from raw posting counts.**
Cuts-vs-growth spread is +0.7% at the t+1 announcement but −1.7% at t+2 —
and t+2 medians run *opposite* the margin thesis (growth +5.1%, cuts −4.6%).
Interpretation: hiring cuts co-move with the growth-stock factor (2022–23
selloff); margins improved after cuts but the stocks didn't reward it net of
that. SPY-adjustment doesn't hedge factor exposure; sample is tiny and
time-clustered.

**NLP features** (`src/nlp_features.py`, lexicon-based; Amazon monthly text
2018–2026 from `fetch_amzn_texts.py`, ~10 postings/mo — noisy, n≈17 qtrs):
- urgency language YoY leads **revenue** growth: r = +0.46 at 2-qtr lead
  (the one feature that correlates with revenue rather than margins)
- years-of-experience demanded (requirement inflation) leads **margin
  compression**: r = −0.54 at 3-qtr lead
- both consistent with a "hiring temperature" story; treat as
  hypothesis-generating given 10 docs/month sampling
- cross-company daily NLP now live for AMZN/DDOG/GTLB/MDB (full text in
  captures). 2026-08-05 baseline: GitLab growth-language 3× peers; Amazon
  min-YoE 3.1 vs 5+ elsewhere; AI-mention share 11–23%.

**Program status**: raw volume = priced/known; the promising directions are
text features (urgency, requirement inflation) and role-mix, which need the
forward panel to accumulate. Daily collection is the compounding asset.

## Hedged event study + role mix (2026-08-05, later)

**Beta-hedged event study** (rolling 120d beta vs QQQ, robust to SPY): the
raw-SPY muddle resolves into a consistent, hedge-robust pattern — **hiring
GROWTH predicts positive post-earnings drift** (median +4.3% at t+1, +6.1%
at t+2 QQQ-hedged; +2.5%/+5.3% SPY-hedged), hiring cuts predict negative
(−4% to −4.7% medians at t+2). Opposite of the naive margin-repair trade:
posting growth reads as management confidence that front-runs beats; the
market pays for growth confirmation, not cost cuts, in these names.
n=40 time-clustered events — promising, not proven. Scaling the panel
(more companies × quarters) is the highest-value next step for this result.

**[SUPERSEDED 2026-08-05 — see "Panel expansion" below. The event-study
result did not survive sample expansion and was never statistically
significant; a permutation test on this same 40-event sample gives p=0.71
(t+1) and p=0.55 (t+2). It was read off medians without a significance
test. Retained here as a record of the error.]**

**Role mix** (`src/rolemix.py`, title-keyword GTM vs ENG; archived Greenhouse
snapshots carry titles only): historical test inconclusive (GTLB+DDOG, 14
pooled quarters, r ≈ +0.15 at k=0 fading by k=3). But the live cross-section
is a clean positioning spectrum — GTM share of GTM+ENG on 2026-08-05:
NVDA 15%, GOOGL 19%, AMZN 31%, MDB 54%, GTLB 61%, DDOG 74%, CRM 75%.
The signal to watch as the panel accrues is *changes* in these shares.

## Next steps

1. Extend Wayback harvest to Greenhouse-API companies + Netflix `/api/` archives
2. Stand up daily forward collector (cron) for the full universe → parquet
3. Ingest H-1B LCA files for 2008-present salary/volume panel
4. NLP features on archived Amazon descriptions (full text is in the snapshots)
5. Panel regression: hiring features(t) → revenue growth(t, t+1); event study on
   earnings dates

## Panel expansion to 8 companies (2026-08-05, final)

Added GOOGL (careers API `count`), TSLA (`cua-api/apps/careers/state`, carries
per-listing titles + departments), PLTR and RBLX. Rejected: META (robots.txt),
MTCH (only department-filtered snapshots archived — no board total), DUOL
(only single-job detail pages archived). Harvester now skips `/jobs/{id}`
detail URLs so they can't crowd out a month's board snapshot.

Panel: **8 companies, 73 pooled company-quarters** (was 4 / 41).

| test | 4-co result | 8-co result | verdict |
|---|---|---|---|
| hiring YoY → revenue YoY | r ≈ 0 | r ≈ +0.05..+0.08 | null confirmed |
| hiring YoY → margin change | −0.34 (k=2) | **−0.26 (k=3)** | survives, attenuated |
| event study spread (QQQ-hedged) | −2.28% (t+2) | −0.26%, **p=0.92** | **no edge** |
| GTM-share change → revenue | +0.15 (n=14) | −0.05 (n=35) | null |

**Correction to yesterday's headline.** The "hiring growth → +4-6% post-earnings
drift" claim does not hold. Doubling the sample flipped the t+1 sign and
collapsed t+2 to ~0, and a permutation test shows neither the old nor the new
spread was ever significant (old: p=0.71/0.55; new: p=0.26/0.92). The original
read was taken off medians in a 40-event, time-clustered sample without a
significance test. **There is no demonstrated tradeable edge in posting counts.**

**What survives all sample expansions:** the negative hiring→margin lead
(now −0.26 at 3 quarters, 8 companies). Direction stable across every cut;
magnitude shrinks as n grows, which is what a real-but-modest effect does.

**Method note now enforced:** every directional claim needs a permutation
p-value before it goes in this file. Medians in a clustered sample are not
evidence.

**Where this leaves the program.** Posting counts, role mix, and H-1B volumes
are all null-to-weak against returns. The untested ground is the text features
(urgency, requirement inflation) which showed the only revenue-leading
signal (+0.46) — but on a 10-doc/month Amazon sample. Those need the forward
panel's full descriptions across 9 companies to test properly, which is why
daily collection remains the compounding asset.
