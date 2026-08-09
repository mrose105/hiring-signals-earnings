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

## Sentiment, scope and salary (2026-08-05, evening)

New modules: `text_features.py` (Loughran-McDonald finance tone + scope),
`salary_features.py` (posted pay, H-1B wages, implied payroll commitment),
`analyze_salary_scope.py` (hypothesis tests with correction + robustness).

### Structured fields found that we were not reading
- **Datadog** publishes `Pay Transparency Range` metadata: 203/432 postings
  carry min/max USD. A real posted-wage panel, refreshed daily.
- **Datadog** also tags `IC or MG` (353/78); **MongoDB** has a full `Job Level`
  ladder (IC → People Manager → Director → SVP); **Amazon** exposes
  `job_family` (Fulfillment Center 376 vs Software Development 236 — the
  warehouse/tech mix is directly observable).
- Pay in free text is sparse by comparison (Amazon 104/10,000 postings).

### THE FIRST RESULT THAT SURVIVES EVERYTHING
**H-1B median offered wage YoY → operating-margin change, 4 quarters ahead:
r = +0.133, n=174, 8 companies, permutation p = 0.002.** Survives Bonferroni
correction for the 5 lags tested (threshold 0.010), and leave-one-company-out
is stable across all 8 drops (r spans +0.106 to +0.217 — no single company
carries it).

Sign is **positive**, which inverts the naive intuition: paying up does *not*
presage margin compression a year out. Same-quarter is weakly negative
(r = −0.074, p = 0.069) — the cost hits immediately — then turns positive by
k=4 as revenue grows into the higher cost base. Reads as a confidence signal:
firms bid for talent when they can see demand, and a year later the margin
is better, not worse.

**Robustness (run 2026-08-05, all strengthen it):**

| check | r | p |
|---|---|---|
| Pearson baseline | +0.133 | 0.002 |
| **Spearman (rank, outlier-immune)** | **+0.297** | **<0.001** |
| Winsorized 5/95 | +0.129 | 0.003 |
| Only companies with >=18 qtrs (drops NFLX/NVDA) | +0.289 | <0.001 |
| First half of sample | +0.167 | - |
| Second half of sample | +0.147 | - |

The Pearson figure was *attenuated* by outliers, not inflated by them: thin
quarters produce wild wage medians (NFLX +161%, AMZN -37%), and removing or
ranking them roughly doubles the coefficient. Spearman rho = 0.30 is the
honest headline (~9% of variance). Stability across both halves is what the
event-study result never had.

Remaining limits: overlapping YoY windows leave serial correlation the
within-company permutation does not fully remove; wage medians require >=15
filings/quarter so coverage is uneven; H-1B filings skew technical and
US-based, so this is not the whole workforce.

### Wage inflation cross-section (H-1B certified medians, 2019 → 2025)
CRM +58%, DDOG +49%, MDB +47%, NFLX +46%, GOOGL +38%, NVDA +33%, MSFT +22%,
META +15%, AAPL +12%, **AMZN +7%**. Amazon is holding wages nearly flat while
Salesforce pays up hard — a large dispersion in cost-structure trajectory that
the raw posting counts completely miss.

### Implied payroll commitment (openings x median posted pay)
A balance-sheet read of the job board. Sized against TTM revenue, TTM opex and
liquidity. Datadog: 432 openings x $170k = $73M ≈ 2.0% of revenue, 2.5% of
opex, 1.5% of cash. Amazon's is censored by the 10k API cap and flagged.
Explicitly a hiring-intensity index, not a payroll forecast: openings aren't
hires, base pay isn't total comp, bands aren't offers.

### Did not survive
- **Seniority change → margin** (up-levelling): k=1 r = +0.425, p = 0.033 —
  fails the corrected threshold (0.010), 4 companies / 34 quarters. Suggestive
  only; retest as the title panel grows.
- **LM tone on Amazon text**: lm_positive (r = −0.565), breadth (r = +0.756),
  lm_negative (r = +0.488) all p < 0.05 uncorrected — but the lag is chosen by
  best |r| across 6 features x 4 lags, so the honest threshold is p < 0.0021
  and **none survive**. 49 months x ~10 docs of one company. The module now
  prints this caveat itself.

## Out-of-sample replication (2026-08-06)

The wage finding was derived on 8 mega-cap companies. To test whether it was an
artifact of that selection, the H-1B universe was expanded from 11 employers to
40 (semis, enterprise software, security, consumer internet), re-ingesting all
nine fiscal years: **222,793 filings, up from 150,921**. CIKs now come from
SEC's own ticker→CIK mapping rather than being hand-entered.

Panel: **37 companies, 553 pooled quarters** (was 8 / 174).

| Cut | r | n | p |
|---|---|---|---|
| Full panel, Pearson | +0.106 | 553 | 0.011 |
| Full panel, **Spearman** | **+0.168** | 553 | **0.002** |
| Winsorized 5/95 | +0.106 | 553 | 0.011 |
| Companies with >=18 quarters | +0.142 | 226 | 0.005 |
| Original 8 companies (in-sample) | +0.133 | 174 | — |
| **The 29 new companies (out-of-sample)** | **+0.141** | 379 | **0.035** |

**It replicates out of sample.** The 29 companies that had no role in forming the
hypothesis show +0.141 — slightly *stronger* than the original eight. Because the
4-quarter lag was pre-specified from the first panel, this is a single
pre-registered test, so p = 0.035 needs no multiple-testing penalty. Leave-one-out
across all 37 companies spans +0.059 to +0.131.

**Two corrections to the earlier write-up:**

1. *The cost-drag half of the story does not hold.* On 8 companies the same-quarter
   correlation was −0.074 (p = 0.069), which supported a tidy "expense lands now,
   benefit arrives later" narrative. On 37 companies it is −0.028 (p = 0.53) —
   indistinguishable from zero. Only the 4-quarter-ahead positive relationship
   is real; the immediate cost drag was noise.
2. *The effect is smaller than first reported.* Pearson fell +0.133 → +0.106 and
   Spearman +0.297 → +0.168 as the panel widened. p worsened (0.002 → 0.011)
   despite tripling the sample, which only happens when the effect size shrinks
   faster than power grows. Honest ceiling now: **rho ≈ 0.17, roughly 3% of
   variance.** Real, replicated, and small.

Every other lag (k=0..3) is null on the wide panel, so the signal is specifically
at four quarters — not a general co-movement between wages and profitability.

## Is it price or mix? (2026-08-08)

The finding uses *median offered wage*, which moves for two different reasons:
the company pays more for the same job (**price**), or it hires better-paid
roles (**mix**). Only the first is wage inflation. This mattered because we had
separately measured seniority up-levelling predicting margins in the *same
direction* — exactly what you would see if the two were one effect counted twice.

Added `soc_code` to the H-1B ingest (100% coverage, 218,759 usable filings) and
built a Laspeyres-style mix-controlled index in `src/wage_mix.py`: within-cell
year-over-year wage change, averaged with **fixed prior-year weights**, so
composition cannot move the index. Each specification is run both ways on the
*same* company-quarters, so the raw column is a valid baseline for that subsample.

| cells held constant | raw | mix-controlled | n | cos |
|---|---|---|---|---|
| occupation (loose) | +0.218 | **+0.277** | 344 | 31 |
| occupation (strict) | +0.009 | **+0.091** | 216 | 20 |
| seniority only | +0.052 | **+0.056** | 369 | 28 |
| occupation x seniority | +0.213 | **+0.281** | 357 | 31 |

**Verdict: it is price, not mix.** The controlled index is stronger than raw in
*every* specification — holding composition constant does not remove the signal,
it sharpens it, which means role mix was adding noise rather than creating the
effect. The original interpretation stands: this is about what companies pay for
labour, not which roles they buy.

**New caveat, and it is a real one.** The raw baseline swings from +0.009 to
+0.218 across these subsamples on filter thresholds alone. The full-panel figure
(+0.106, n=553) sits inside that range but the spread is wider than the estimate.
The effect is **consistent in direction and fragile in magnitude** — reliable
enough to reason with, not tight enough to size a position on.

Next: does it predict returns rather than only margins, and does it hold outside
tech (the DOL files cover every sector).
