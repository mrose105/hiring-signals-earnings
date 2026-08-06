"""Pull quarterly revenue history for a company from SEC EDGAR's free XBRL API.

Handles the standard EDGAR quirk that 10-Ks report full-year values: Q4 is
derived as FY minus the three reported quarters.
"""
import json
import os
import urllib.request

# Polite-scraping contact. Set JOBSIGNAL_CONTACT to a real address;
# SEC and archive.org both ask that automated clients identify themselves.
_CONTACT = "jobsignal-research (" + os.environ.get(
    "JOBSIGNAL_CONTACT", "contact-unset") + ")"

UA = {"User-Agent": _CONTACT}

def _load_ciks():
    """Ticker -> zero-padded CIK from SEC's own mapping.

    Cached at data/sec_company_tickers.json; refresh by deleting that file.
    Falls back to a small hardcoded set if the file is absent and the
    download fails, so analysis still runs offline.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "data", "sec_company_tickers.json")
    try:
        if not os.path.exists(path):
            req = urllib.request.Request(
                "https://www.sec.gov/files/company_tickers.json", headers=UA)
            data = urllib.request.urlopen(req, timeout=60).read()
            open(path, "wb").write(data)
        rows = json.load(open(path))
        return {v["ticker"]: str(v["cik_str"]).zfill(10) for v in rows.values()}
    except Exception:
        return {"AMZN": "0001018724", "MSFT": "0000789019", "GOOGL": "0001652044",
                "META": "0001326801", "AAPL": "0000320193", "NVDA": "0001045810",
                "NFLX": "0001065280", "CRM": "0001108524", "DDOG": "0001561550",
                "GTLB": "0001653482", "TSLA": "0001318605", "RBLX": "0001315098",
                "PLTR": "0001321655"}


CIKS = _load_ciks()

REVENUE_TAGS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
]


def _fetch_concept(cik, tag):
    url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{tag}.json"
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def quarterly_concept(ticker, tags):
    """Return {fiscal quarter end 'YYYY-MM-DD': value} for true quarters,
    deriving the 4th quarter from annual totals where only FY is filed."""
    cik = CIKS[ticker]
    facts = []
    for tag in tags:
        try:
            facts.extend(_fetch_concept(cik, tag)["units"]["USD"])
        except Exception:
            continue
    # keep the latest-filed value per (start, end) period
    periods = {}
    for f in facts:
        if "start" not in f or "end" not in f:
            continue
        key = (f["start"], f["end"])
        if key not in periods or f.get("filed", "") > periods[key].get("filed", ""):
            periods[key] = f

    from datetime import date

    def _d(s):
        return date(*map(int, s.split("-")))

    quarters, annuals = {}, {}
    for (start, end), f in periods.items():
        days = (_d(end) - _d(start)).days
        if 80 <= days <= 100:
            quarters[end] = f["val"]
        elif 350 <= days <= 380:
            annuals[(start, end)] = f["val"]

    # derive missing Q4s (or any missing 4th quarter) from annual totals
    for (start, end), fy_val in annuals.items():
        covered = {e: v for e, v in quarters.items() if start <= e <= end}
        if len(covered) == 3 and end not in quarters:
            quarters[end] = fy_val - sum(covered.values())
    return dict(sorted(quarters.items()))


def quarterly_revenue(ticker):
    return quarterly_concept(ticker, REVENUE_TAGS)


def quarterly_operating_income(ticker):
    return quarterly_concept(ticker, ["OperatingIncomeLoss"])


def quarterly_rnd(ticker):
    return quarterly_concept(ticker, ["ResearchAndDevelopmentExpense"])


def quarterly_sales_marketing(ticker):
    return quarterly_concept(ticker, ["SellingAndMarketingExpense",
                                      "SellingGeneralAndAdministrativeExpense"])


def quarterly_opex(ticker):
    return quarterly_concept(ticker, ["OperatingExpenses",
                                      "CostsAndExpenses"])


def instant_concept(ticker, tags):
    """Point-in-time balance-sheet facts {as-of date: value}.

    Unlike income-statement items these carry only an `end` date, so the
    duration logic in quarterly_concept does not apply.
    """
    cik = CIKS[ticker]
    facts = []
    for tag in tags:
        try:
            facts.extend(_fetch_concept(cik, tag)["units"]["USD"])
        except Exception:
            continue
    out = {}
    for f in facts:
        if "start" in f:  # duration fact, not a balance
            continue
        end = f.get("end")
        if not end:
            continue
        # keep the most recently filed value for each as-of date
        if end not in out or f.get("filed", "") > out[end][1]:
            out[end] = (f["val"], f.get("filed", ""))
    return {k: v[0] for k, v in sorted(out.items())}


def quarterly_cash(ticker):
    """Cash + equivalents + short-term investments (liquidity for runway)."""
    cash = instant_concept(ticker, ["CashAndCashEquivalentsAtCarryingValue"])
    sti = instant_concept(ticker, ["ShortTermInvestments",
                                   "MarketableSecuritiesCurrent",
                                   "AvailableForSaleSecuritiesDebtSecuritiesCurrent"])
    return {d: cash[d] + sti.get(d, 0) for d in cash}


if __name__ == "__main__":
    import sys
    rev = quarterly_revenue(sys.argv[1] if len(sys.argv) > 1 else "AMZN")
    for end, val in rev.items():
        print(end, f"{val/1e9:.2f}B")
