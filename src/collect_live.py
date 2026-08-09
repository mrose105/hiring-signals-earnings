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

# Polite-scraping contact. Set JOBSIGNAL_CONTACT to a real address;
# SEC and archive.org both ask that automated clients identify themselves.
_CONTACT = "jobsignal-research (" + os.environ.get(
    "JOBSIGNAL_CONTACT", "contact-unset") + ")"

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "..", "data", "live")
UA = {"User-Agent": _CONTACT,
      "Content-Type": "application/json"}
# msft/google edges reject non-browser user agents
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
              "Accept": "application/json"}


def _get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def collect_greenhouse(endpoint):
    d = _get(endpoint + "?content=true")  # content=true includes descriptions
    return {"total": len(d.get("jobs", [])), "jobs": d.get("jobs", [])}


WORKDAY_TOTAL_CAP = 2000  # workday reports at most this in `total`


def collect_workday(endpoint, page_size=20, max_pages=1500):
    """Workday CXS board.

    `total` is censored at 2000 — a filtered subquery returns 2000 too, and
    paging past offset 2000 keeps yielding postings. When we hit the cap we
    page to exhaustion and report the true count instead, flagging that the
    reported total was censored.
    """
    jobs, offset, reported = [], 0, None
    while offset // page_size < max_pages:
        d = _post(endpoint, {"appliedFacets": {}, "limit": page_size,
                             "offset": offset, "searchText": ""})
        if reported is None:  # workday only reports total on the first page
            reported = d.get("total", 0)
        page = d.get("jobPostings", [])
        if not page:
            break
        jobs.extend(page)
        offset += page_size
        # below the cap the reported total is trustworthy; stop when reached
        if reported < WORKDAY_TOTAL_CAP and offset >= reported:
            break
        time.sleep(0.3)
    capped = reported is not None and reported >= WORKDAY_TOTAL_CAP
    return {"total": len(jobs) if capped else reported,
            "reported_total": reported, "total_was_censored": capped,
            "jobs": jobs}


def collect_amazon(endpoint, page_size=100, max_pages=100):
    jobs, offset, hits = [], 0, None
    while offset < (hits if hits is not None else 1) and offset // page_size < max_pages:
        d = _get(f"{endpoint}?result_limit={page_size}&offset={offset}")
        hits = d.get("hits", 0)
        jobs.extend(d.get("jobs", []))
        offset += page_size
        time.sleep(0.5)
    return {"total": hits, "hits_capped": hits == 10000, "jobs": jobs}


def collect_msft(endpoint, page_size=10, max_pages=20):
    """Eightfold pcsx. Rate-limits hard: 429s need backoff or the whole
    company silently drops out of the daily capture."""
    jobs, start, count = [], 0, None
    while start < (count if count is not None else 1) and start // page_size < max_pages:
        url = (f"{endpoint}?domain=microsoft.com&start={start}"
               f"&num={page_size}&sort_by=timestamp")
        d = None
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, headers=BROWSER_UA)
                d = json.load(urllib.request.urlopen(req, timeout=60))["data"]
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 4:
                    raise
                time.sleep(15 * (attempt + 1))
        if d is None:
            break
        count = d.get("count", 0)
        page = d.get("positions", [])
        if not page:
            break
        jobs.extend(page)
        start += page_size
        time.sleep(2.0)
    return {"total": count, "jobs": jobs}


def collect_google_html(endpoint, max_pages=10):
    import re
    jobs, total = [], None
    for page in range(1, max_pages + 1):
        req = urllib.request.Request(f"{endpoint}?page={page}", headers=BROWSER_UA)
        html = urllib.request.urlopen(req, timeout=60).read().decode(errors="replace")
        if total is None:
            m = re.search(r"of (\d+) rows", html)
            total = int(m.group(1)) if m else None
        ids = re.findall(r'jobs/results/(\d+)-([a-z0-9-]+)', html)
        if not ids:
            break
        jobs.extend({"id": i, "slug": s} for i, s in dict(ids).items())
        time.sleep(0.5)
    return {"total": total, "jobs": jobs}


def collect_lever(endpoint):
    """Lever returns a bare array of full postings."""
    jobs = _get(endpoint + "?mode=json")
    return {"total": len(jobs), "jobs": jobs}


def collect_eightfold(endpoint, page_size=10, max_pages=80):
    """Eightfold apply/v2 board (Netflix). Carries full job_description.

    The API hard-caps each response at 10 positions whatever `num` asks for,
    so advance by what actually came back rather than by the requested size.
    """
    domain = endpoint.split("domain=")[1].split("&")[0]
    base = endpoint.split("?")[0]
    jobs, start, count, pages = [], 0, None, 0
    while start < (count if count is not None else 1) and pages < max_pages:
        req = urllib.request.Request(
            f"{base}?domain={domain}&start={start}&num={page_size}",
            headers=BROWSER_UA)
        d = json.load(urllib.request.urlopen(req, timeout=60))
        count = d.get("count", 0)
        page = d.get("positions", [])
        if not page:
            break
        jobs.extend(page)
        start += len(page)
        pages += 1
        time.sleep(0.6)
    return {"total": count, "jobs": jobs}


ROUTES = {"greenhouse": collect_greenhouse, "workday": collect_workday,
          "custom_json": collect_amazon, "msft_pcsx": collect_msft,
          "google_html": collect_google_html, "lever": collect_lever,
          "eightfold": collect_eightfold}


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
        if route not in ROUTES:
            continue
        out_path = os.path.join(out_dir, f"{ticker}.json.gz")
        if os.path.exists(out_path):
            continue
        try:
            result = ROUTES[route](cfg["endpoint"])
            if not result.get("total"):
                # never persist an empty capture: the file would suppress
                # tomorrow's retry and leave a hole in the series
                print(f"{ticker}: no total returned, not written", flush=True)
                continue
            result["collected_at"] = today
            with gzip.open(out_path, "wt") as f:
                json.dump(result, f)
            print(f"{ticker}: {result.get('total')} postings", flush=True)
        except Exception as e:
            print(f"{ticker}: FAILED {e}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
