"""Re-fetch monthly archived Greenhouse snapshots (GTLB, DDOG) storing job
titles per month -> data/{ticker}_titles_monthly.jsonl, for role-mix features.
"""
import json
import os
import sys
import time

from wayback_harvest import SOURCES, clean_snapshots, pick_monthly, _get, DATA


def harvest_titles(ticker):
    src = SOURCES[ticker]
    snaps = clean_snapshots(src["cdx_url"], src["benign"])
    picks = pick_monthly(snaps)
    out_path = os.path.join(DATA, f"{ticker}_titles_monthly.jsonl")
    done = set()
    if os.path.exists(out_path):
        done = {json.loads(l)["month"] for l in open(out_path) if l.strip()}
    with open(out_path, "a") as out:
        for month, (ts, orig) in picks.items():
            if month in done:
                continue
            for attempt in range(3):
                try:
                    txt = _get(f"http://web.archive.org/web/{ts}id_/{orig}") \
                        .decode(errors="replace").strip()
                    if txt and txt[0] not in "{[" and "(" in txt:
                        txt = txt[txt.index("(") + 1:txt.rindex(")")]
                    jobs = json.loads(txt).get("jobs", [])
                    titles = [j.get("title", "") for j in jobs]
                    out.write(json.dumps({"month": month, "ts": ts,
                                          "titles": titles}) + "\n")
                    out.flush()
                    print(f"{ticker} {month}: {len(titles)} titles", flush=True)
                    break
                except Exception as e:
                    print(f"{ticker} {month} attempt {attempt+1}: {e}", flush=True)
                    time.sleep(20 * (attempt + 1))
            time.sleep(3)


if __name__ == "__main__":
    for t in sys.argv[1:] or ["GTLB", "DDOG"]:
        harvest_titles(t)
    print("done", flush=True)
