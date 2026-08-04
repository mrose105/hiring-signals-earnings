# jobsignal

Research project: do job postings (volume, role mix, salary, description
language) lead quarterly earnings for top tech companies?

**Start with [`RESEARCH_PLAN.md`](RESEARCH_PLAN.md)** — hypothesis, verified
data sources, architecture, pilot results, and known pitfalls.

## Layout

```
universe.yaml                 company → collection route + endpoint
src/
  collect_live.py             daily forward scraper (cron) → data/live/{date}/
  pilot_amazon_series.py      Wayback Machine historical backfill (Amazon)
  earnings.py                 SEC EDGAR quarterly fundamentals (free)
  analyze_pilot.py            join hiring ↔ earnings, lead/lag correlations
data/
  amazon_hiring_monthly.csv   derived series 2018–2026 (committed; slow to rebuild)
  live/                       raw daily captures (gitignored)
```

## Running

```bash
python3 src/collect_live.py        # one daily capture of the universe
python3 src/analyze_pilot.py       # pilot: Amazon hiring vs revenue/margins
python3 src/earnings.py AMZN       # quarterly revenue for any ticker in CIKS
```

No dependencies beyond the Python 3 standard library.

## Headline pilot result (2026-08-04)

Amazon 2020–2023 (11 usable quarters): hiring growth did **not** predict
revenue growth, but inversely predicted **operating-margin change two quarters
ahead (r = −0.95)** — the 2022 posting collapse front-ran 2023's margin
expansion. One company, one macro cycle: needs the cross-company panel before
being believed.
