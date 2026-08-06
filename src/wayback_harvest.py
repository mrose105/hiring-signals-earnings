"""Generic Wayback Machine harvester: build monthly open-postings series for any
company whose careers JSON API was archived.

Usage: python3 wayback_harvest.py NFLX GTLB DDOG
Writes data/{ticker}_hiring_monthly.csv (month, snapshot_ts, openings).
"""
import gzip
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from urllib.parse import urlparse, parse_qs

# Polite-scraping contact. Set JOBSIGNAL_CONTACT to a real address;
# SEC and archive.org both ask that automated clients identify themselves.
_CONTACT = "jobsignal-research (" + os.environ.get(
    "JOBSIGNAL_CONTACT", "contact-unset") + ")"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
UA = {"User-Agent": _CONTACT}

# cdx_url: pattern whose snapshots to list; count(): openings from parsed JSON;
# benign: query params allowed to carry values without filtering the count
SOURCES = {
    "NFLX": {
        "cdx_url": "jobs.netflix.com/api/search*",
        "count": lambda d: d.get("info", {}).get("postings", {}).get("total_result_count"),
        "benign": {"page", "sort_by", "sort"},
    },
    "GTLB": {
        "cdx_url": "boards-api.greenhouse.io/v1/boards/gitlab/jobs*",
        "count": lambda d: len(d["jobs"]) if "jobs" in d else None,
        "benign": {"content", "callback", "_", "questions"},  # JSONP wrapper params
    },
    "DDOG": {
        "cdx_url": "boards-api.greenhouse.io/v1/boards/datadog/jobs*",
        "count": lambda d: len(d["jobs"]) if "jobs" in d else None,
        "benign": {"content", "callback", "_", "questions"},
    },
    "RBLX": {
        "cdx_url": "boards-api.greenhouse.io/v1/boards/roblox/jobs*",
        "count": lambda d: len(d["jobs"]) if "jobs" in d else None,
        "benign": {"content", "callback", "_", "questions"},
    },
    "GOOGL": {
        # careers.google.com API reports a true total in `count`
        "cdx_url": "careers.google.com%2Fapi%2Fv3%2Fsearch*",
        "count": lambda d: d.get("count"),
        "benign": {"page_size", "page", "sort_by", "hl", "jlo", "degree", "jex"},
    },
    "TSLA": {
        # cua-api state payload embeds every listing (id, title, department)
        "cdx_url": "tesla.com/cua-api/apps/careers/state*",
        "count": lambda d: len(d["listings"]) if "listings" in d else None,
        "benign": {"lang", "region", "country"},
        "titles": lambda d: [j.get("t", "") for j in d.get("listings", [])],
    },
    "PLTR": {
        "cdx_url": "api.lever.co/v0/postings/palantir*",
        "count": lambda d: len(d) if isinstance(d, list) else None,
        "benign": {"mode"},
        "titles": lambda d: [j.get("text", "") for j in d] if isinstance(d, list) else [],
    },
}


def _get(url, timeout=90):
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw


def clean_snapshots(cdx_url, benign):
    url = ("http://web.archive.org/cdx/search/cdx"
           f"?url={cdx_url}&output=json&filter=statuscode:200")
    rows = json.loads(_get(url, timeout=120))[1:]
    clean = []
    for r in rows:
        ts, orig = r[1], r[2]
        parts = urlparse(orig)
        # /jobs/12345 is a single-posting detail page, not the board listing
        if re.search(r"/(jobs|postings)/[^/]*\d{4,}", parts.path):
            continue
        q = parse_qs(parts.query)
        if any(v and v[0] for k, v in q.items() if k not in benign):
            continue
        clean.append((ts, orig))
    return clean


def pick_monthly(snaps):
    by_month = defaultdict(list)
    for ts, orig in snaps:
        by_month[ts[:6]].append((ts, orig))
    return {m: sorted(v)[len(v) // 2] for m, v in sorted(by_month.items())}


def harvest(ticker):
    src = SOURCES[ticker]
    snaps = None
    for attempt in range(4):
        try:
            snaps = clean_snapshots(src["cdx_url"], src["benign"])
            break
        except Exception as e:
            print(f"{ticker} CDX attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(60 * (attempt + 1))
    if snaps is None:
        print(f"{ticker}: CDX listing unavailable, skipping", flush=True)
        return
    picks = pick_monthly(snaps)
    print(f"{ticker}: {len(snaps)} clean snapshots -> {len(picks)} monthly picks",
          flush=True)
    out_path = os.path.join(DATA, f"{ticker}_hiring_monthly.csv")
    done = set()
    if os.path.exists(out_path):
        with open(out_path) as f:
            done = {line.split(",")[0] for line in f.readlines()[1:]}
    titles_path = os.path.join(DATA, f"{ticker}_titles_monthly.jsonl")
    titles_out = open(titles_path, "a") if src.get("titles") else None
    with open(out_path, "a" if done else "w") as out:
        if not done:
            out.write("month,snapshot_ts,openings\n")
        for month, (ts, orig) in picks.items():
            if month in done:
                continue
            for attempt in range(3):
                try:
                    txt = _get(f"http://web.archive.org/web/{ts}id_/{orig}") \
                        .decode(errors="replace").strip()
                    if txt and txt[0] not in "{[" and "(" in txt:  # JSONP
                        txt = txt[txt.index("(") + 1:txt.rindex(")")]
                    d = json.loads(txt)
                    n = src["count"](d)
                    if n is not None:
                        out.write(f"{month},{ts},{n}\n")
                        out.flush()
                        print(f"{ticker} {month} openings={n}", flush=True)
                    if titles_out:
                        titles_out.write(json.dumps(
                            {"month": month, "ts": ts,
                             "titles": src["titles"](d)}) + "\n")
                        titles_out.flush()
                    break
                except Exception as e:
                    print(f"{ticker} {month} attempt {attempt+1} failed: {e}",
                          flush=True)
                    time.sleep(20 * (attempt + 1))  # archive.org throttles hard
            time.sleep(3)
    if titles_out:
        titles_out.close()


if __name__ == "__main__":
    for t in sys.argv[1:] or ["NFLX"]:
        harvest(t)
    print("done", flush=True)
