"""Re-fetch the monthly Amazon Wayback snapshots already identified in
data/amazon_hiring_monthly.csv and store the full job texts (each snapshot
carries ~10 complete postings) to data/amzn_snapshot_texts.jsonl for NLP.
"""
import csv
import gzip
import json
import os
import sys
import time
import urllib.request

# Polite-scraping contact. Set JOBSIGNAL_CONTACT to a real address;
# SEC and archive.org both ask that automated clients identify themselves.
_CONTACT = "jobsignal-research (" + os.environ.get(
    "JOBSIGNAL_CONTACT", "contact-unset") + ")"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
UA = {"User-Agent": _CONTACT}
KEEP = ("id", "title", "posted_date", "job_category", "team", "description",
        "basic_qualifications", "preferred_qualifications", "city", "country_code")


def main():
    out_path = os.path.join(DATA, "amzn_snapshot_texts.jsonl")
    done = set()
    if os.path.exists(out_path):
        with open(out_path) as f:
            done = {json.loads(line)["month"] for line in f if line.strip()}
    rows = list(csv.DictReader(open(os.path.join(DATA, "amazon_hiring_monthly.csv"))))
    # ts -> exact archived URL (query variants matter; nearest-snapshot redirects don't)
    orig_by_ts = dict(json.load(open(os.path.join(DATA, "amzn_clean_snaps.json"))))
    with open(out_path, "a") as out:
        for row in rows:
            month, ts = row["month"], row["snapshot_ts"]
            if month in done or ts not in orig_by_ts:
                continue
            url = f"http://web.archive.org/web/{ts}id_/{orig_by_ts[ts]}"
            for attempt in range(3):
                try:
                    req = urllib.request.Request(url, headers=UA)
                    raw = urllib.request.urlopen(req, timeout=90).read()
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    jobs = json.loads(raw).get("jobs") or []
                    slim = [{k: j.get(k) for k in KEEP} for j in jobs]
                    out.write(json.dumps({"month": month, "ts": ts, "jobs": slim}) + "\n")
                    out.flush()
                    print(f"{month}: {len(slim)} jobs", flush=True)
                    break
                except Exception as e:
                    print(f"{month} attempt {attempt+1} failed: {e}", flush=True)
                    time.sleep(20 * (attempt + 1))
            time.sleep(3)
    print("done", flush=True)


if __name__ == "__main__":
    sys.exit(main())
