"""Sentiment, tone and scope features from job-description text.

Two feature families:

TONE — Loughran-McDonald finance dictionary (the standard for financial text;
general-purpose sentiment mislabels words like "liability" or "aggressive").
Rates per 1,000 words: negative, positive, uncertainty, constraining,
litigious, strong/weak modal.

SCOPE — what the role actually is, not how it's written:
  seniority     ladder position from title (intern .. VP+), 0-6
  is_manager    people-management role
  span          "lead a team of N" / "manage N" — explicit span of control
  breadth       cross-functional and ownership language
  yoe           minimum years of experience demanded
  desc_len      description length

Scope matters because mix shifts are cost decisions: down-leveling (juniors
replacing seniors) is margin defence; up-leveling into staff/principal roles
is a capability bet that shows up in opex before it shows up in revenue.
"""
import csv
import html
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
LM_PATH = os.path.join(DATA, "lexicons", "LoughranMcDonald_MasterDictionary.csv")

LM_CATEGORIES = ("Negative", "Positive", "Uncertainty", "Litigious",
                 "Constraining", "Strong_Modal", "Weak_Modal")
_LM_CACHE = {}

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]+")
TAG_RE = re.compile(r"<[^>]+>")


def load_lm():
    """{category: set(words)} from the LM master dictionary."""
    if _LM_CACHE:
        return _LM_CACHE
    if not os.path.exists(LM_PATH):
        raise FileNotFoundError(
            f"LM dictionary missing at {LM_PATH} — see README for the download")
    for cat in LM_CATEGORIES:
        _LM_CACHE[cat] = set()
    with open(LM_PATH, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            word = (row.get("Word") or "").strip().lower()
            if not word:
                continue
            for cat in LM_CATEGORIES:
                if row.get(cat) not in ("0", "", None):
                    _LM_CACHE[cat].add(word)
    return _LM_CACHE


# --- scope lexicons -------------------------------------------------------
SENIORITY = [  # checked high to low; first match wins
    (6, re.compile(r"\b(chief|c[teofi]o|svp|senior vice president|vice president|"
                   r"\bvp\b|head of|general manager)\b", re.I)),
    (5, re.compile(r"\b(senior director|sr\.? director|director)\b", re.I)),
    (4, re.compile(r"\b(senior manager|sr\.? manager|group manager|"
                   r"engineering manager|manager)\b", re.I)),
    (3, re.compile(r"\b(principal|staff|distinguished|fellow|architect|lead)\b", re.I)),
    (2, re.compile(r"\b(senior|sr\.?|snr)\b", re.I)),
    (0, re.compile(r"\b(intern|internship|new grad|university|graduate|apprentice|"
                   r"co-?op|entry.level|junior|jr\.?|associate|\bi\b|\b1\b)\b", re.I)),
]
MANAGER_RE = re.compile(r"\b(manager|director|head of|vp\b|vice president|chief|"
                        r"supervisor|lead a team|people manager)\b", re.I)
SPAN_RE = re.compile(r"\b(?:team of|manage|lead|leading|supervis\w+)\s+"
                     r"(?:a\s+)?(?:team\s+of\s+)?(\d{1,3})\s*(?:\+)?\s*"
                     r"(?:people|engineers|reports|direct reports|members|staff)", re.I)
BREADTH_RE = re.compile(r"\b(cross-?functional|end-?to-?end|company-?wide|"
                        r"org-?wide|multiple teams|stakeholders|"
                        r"strategy|roadmap|own(?:s|ership)? of)\b", re.I)
YOE_RE = re.compile(r"(\d{1,2})\+?\s*(?:or more\s*)?years?", re.I)
URGENCY_RE = re.compile(r"\b(immediately|urgent|fast-?paced|hit the ground running|"
                        r"asap|high[- ]velocity|move fast|tight deadlines?)\b", re.I)


def clean_text(raw):
    return TAG_RE.sub(" ", html.unescape(str(raw or "")))


def seniority_level(title):
    t = str(title or "")
    for level, rx in SENIORITY:
        if rx.search(t):
            return level
    return 1  # unmarked IC (e.g. "Software Engineer")


def features(title, body):
    """Tone + scope features for one posting."""
    lm = load_lm()
    text = clean_text(body)
    words = [w.lower() for w in WORD_RE.findall(text)]
    n = max(len(words), 1)
    out = {f"lm_{c.lower()}": sum(w in lm[c] for w in words) / n * 1000
           for c in LM_CATEGORIES}
    yoes = [int(m) for m in YOE_RE.findall(text) if 0 < int(m) <= 20]
    spans = [int(m) for m in SPAN_RE.findall(text) if 0 < int(m) <= 500]
    out.update({
        "seniority": seniority_level(title),
        "is_manager": 1.0 if MANAGER_RE.search(str(title or "")) else 0.0,
        "span": min(spans) if spans else None,
        "breadth": len(BREADTH_RE.findall(text)) / n * 1000,
        "urgency": len(URGENCY_RE.findall(text)) / n * 1000,
        "yoe": min(yoes) if yoes else None,
        "desc_len": len(text),
        "words": len(words),
    })
    return out


def aggregate(rows):
    """Mean/share summary over a list of per-posting feature dicts."""
    if not rows:
        return {}
    out = {}
    for k in rows[0]:
        vals = [r[k] for r in rows if r.get(k) is not None]
        if vals:
            out[k] = statistics.mean(vals)
    out["n"] = len(rows)
    out["manager_share"] = statistics.mean(r["is_manager"] for r in rows)
    out["span_share"] = sum(1 for r in rows if r.get("span")) / len(rows)
    for lvl, name in ((0, "junior"), (2, "senior"), (3, "staff_plus")):
        if name == "staff_plus":
            out[f"share_{name}"] = sum(1 for r in rows if r["seniority"] >= 3) / len(rows)
        else:
            out[f"share_{name}"] = sum(1 for r in rows if r["seniority"] == lvl) / len(rows)
    return out


# --- corpus loaders -------------------------------------------------------
def live_postings(day_dir):
    """[(ticker, title, body)] from one daily capture directory."""
    import glob
    import gzip
    import json
    out = []
    for path in sorted(glob.glob(os.path.join(day_dir, "*.json.gz"))):
        ticker = os.path.basename(path).split(".")[0]
        d = json.loads(gzip.open(path, "rt").read())
        for j in d.get("jobs", []):
            if not isinstance(j, dict):
                continue
            title = j.get("title") or j.get("name") or j.get("text") or ""
            body = " ".join(str(j.get(k) or "") for k in
                            ("description", "basic_qualifications",
                             "preferred_qualifications", "content"))
            if len(body) > 200:
                out.append((ticker, title, body))
    return out


def main():
    import glob
    days = sorted(glob.glob(os.path.join(DATA, "live", "*")))
    if not days:
        print("no live captures yet")
        return
    posts = live_postings(days[-1])
    by_ticker = {}
    for ticker, title, body in posts:
        by_ticker.setdefault(ticker, []).append(features(title, body))

    print(f"text features — {os.path.basename(days[-1])}\n")
    hdr = (f"{'tkr':<6}{'n':>5}{'neg':>7}{'pos':>7}{'uncert':>7}{'constr':>7}"
           f"{'senior':>7}{'staff+':>7}{'mgr':>6}{'yoe':>5}{'words':>7}")
    print(hdr)
    print("-" * len(hdr))
    for ticker, rows in sorted(by_ticker.items()):
        a = aggregate(rows)
        print(f"{ticker:<6}{a['n']:>5}{a['lm_negative']:>7.2f}{a['lm_positive']:>7.2f}"
              f"{a['lm_uncertainty']:>7.2f}{a['lm_constraining']:>7.2f}"
              f"{a['seniority']:>7.2f}{a['share_staff_plus']:>7.1%}"
              f"{a['manager_share']:>6.1%}{a.get('yoe', 0):>5.1f}{a['words']:>7.0f}")


if __name__ == "__main__":
    sys.exit(main())
