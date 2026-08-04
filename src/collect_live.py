"""Daily forward collector: snapshot open postings for the universe into
data/live/{DATE}/{TICKER}.json. Run from cron once a day; each file is a full
point-in-time capture so features can be recomputed later without re-scraping.

Routes implemented: greenhouse, workday, amazon custom. Browser-only sites
(META, GOOGL, AAPL, MSFT) are skipped here — collect via Playwright later.
"""
import gzip
import json
import os
import sys
import time
import urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "..", "data", "live")
UA = {"User-Agent": "jobsignal-research (contact-unset)",
      "Content-Type": "application/json"}


def _get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def collect_greenhouse(endpoint):
    d = _get(endpoint + "?content=true")  # content=true includes descriptions
    return {"total": len(d.get("jobs", [])), "jobs": d.get("jobs", [])}


def collect_workday(endpoint, page_size=20, max_pages=200):
    jobs, offset, total = [], 0, None
    while offset < (total if total is not None else 1) and offset // page_size < max_pages:
        d = _post(endpoint, {"appliedFacets": {}, "limit": page_size,
                             "offset": offset, "searchText": ""})
        if total is None:  # workday only reports total on the first page
            total = d.get("total", 0)
        page = d.get("jobPostings", [])
        if not page:
            break
        jobs.extend(page)
        offset += page_size
        time.sleep(0.3)
    return {"total": total, "jobs": jobs}


def collect_amazon(endpoint, page_size=100, max_pages=100):
    jobs, offset, hits = [], 0, None
    while offset < (hits if hits is not None else 1) and offset // page_size < max_pages:
        d = _get(f"{endpoint}?result_limit={page_size}&offset={offset}")
        hits = d.get("hits", 0)
        jobs.extend(d.get("jobs", []))
        offset += page_size
        time.sleep(0.5)
    return {"total": hits, "hits_capped": hits == 10000, "jobs": jobs}


ROUTES = {"greenhouse": collect_greenhouse, "workday": collect_workday,
          "custom_json": collect_amazon}


def load_universe():
    # minimal YAML read without a dependency: universe.yaml is flat enough
    import re
    path = os.path.join(HERE, "..", "universe.yaml")
    companies, tick = {}, None
    for line in open(path):
        m = re.match(r"^  (\w+):\s*$", line)
        if m:
            tick = m.group(1)
            companies[tick] = {}
        elif tick and ":" in line and line.startswith("    "):
            k, v = line.strip().split(":", 1)
            companies[tick][k.strip()] = v.strip()
    return companies


def main():
    today = date.today().isoformat()
    out_dir = os.path.join(OUT_ROOT, today)
    os.makedirs(out_dir, exist_ok=True)
    for ticker, cfg in load_universe().items():
        route = cfg.get("route")
        if route not in ROUTES or ticker == "NFLX":  # netflix collector TBD
            continue
        out_path = os.path.join(out_dir, f"{ticker}.json.gz")
        if os.path.exists(out_path):
            continue
        try:
            result = ROUTES[route](cfg["endpoint"])
            result["collected_at"] = today
            with gzip.open(out_path, "wt") as f:
                json.dump(result, f)
            print(f"{ticker}: {result.get('total')} postings", flush=True)
        except Exception as e:
            print(f"{ticker}: FAILED {e}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
