"""Build a monthly historical series of Amazon's total job openings from
Wayback Machine snapshots of https://www.amazon.jobs/en/search.json.

Reads the CDX snapshot list (scratchpad amzn_clean_snaps.json or refetches),
picks one snapshot per month, fetches the raw archived JSON, extracts `hits`
(total open postings) plus a few content stats, writes data/amazon_hiring_monthly.csv.
"""
import json
import os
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

# params that may carry a value without filtering the total hits count
BENIGN_NONEMPTY = {
    "result_limit", "offset", "sort", "facets[]", "no_int_redirect",
    "normalized_by_title", "radius", "latitude", "longitude", "distance_type",
}


def get_cdx_snapshots():
    url = ("http://web.archive.org/cdx/search/cdx"
           "?url=amazon.jobs/en/search.json*&output=json&filter=statuscode:200")
    req = urllib.request.Request(url, headers=UA)
    rows = json.load(urllib.request.urlopen(req, timeout=120))[1:]
    clean = []
    for r in rows:
        ts, orig = r[1], r[2]
        q = parse_qs(urlparse(orig).query)
        if any(v and v[0] for k, v in q.items() if k not in BENIGN_NONEMPTY):
            continue  # snapshot of a filtered search; hits would be partial
        clean.append((ts, orig))
    return clean


def pick_monthly(snaps):
    by_month = defaultdict(list)
    for ts, orig in snaps:
        by_month[ts[:6]].append((ts, orig))
    picks = {}
    for month, lst in by_month.items():
        lst.sort()
        picks[month] = lst[len(lst) // 2]  # median snapshot of the month
    return dict(sorted(picks.items()))


def fetch_snapshot(ts, orig):
    url = f"http://web.archive.org/web/{ts}id_/{orig}"
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=90).read()
    if raw[:2] == b"\x1f\x8b":  # some snapshots archived the gzipped body
        import gzip
        raw = gzip.decompress(raw)
    return json.loads(raw)


def main():
    cache = os.path.join(os.environ.get("SNAP_CACHE_DIR", DATA), "amzn_clean_snaps.json")
    if os.path.exists(cache):
        snaps = [tuple(x) for x in json.load(open(cache))]
    else:
        snaps = get_cdx_snapshots()
        json.dump(snaps, open(cache, "w"))
    picks = pick_monthly(snaps)
    print(f"{len(snaps)} clean snapshots -> {len(picks)} monthly picks", flush=True)

    out_path = os.path.join(DATA, "amazon_hiring_monthly.csv")
    done = set()
    if os.path.exists(out_path):
        with open(out_path) as f:
            done = {line.split(",")[0] for line in f.readlines()[1:]}
    mode = "a" if done else "w"
    with open(out_path, mode) as out:
        if not done:
            out.write("month,snapshot_ts,hits,jobs_sampled,mean_desc_chars\n")
        for month, (ts, orig) in picks.items():
            if month in done:
                continue
            for attempt in range(3):
                try:
                    d = fetch_snapshot(ts, orig)
                    hits = d.get("hits")
                    jobs = d.get("jobs") or []
                    desc_lens = [len(j.get("description") or "") for j in jobs]
                    mean_desc = sum(desc_lens) / len(desc_lens) if desc_lens else ""
                    out.write(f"{month},{ts},{hits},{len(jobs)},{mean_desc}\n")
                    out.flush()
                    print(f"{month} {ts} hits={hits}", flush=True)
                    break
                except Exception as e:
                    print(f"{month} attempt {attempt+1} failed: {e}", flush=True)
                    time.sleep(5 * (attempt + 1))
            time.sleep(1.5)  # politeness toward web.archive.org
    print("done", flush=True)


if __name__ == "__main__":
    sys.exit(main())
