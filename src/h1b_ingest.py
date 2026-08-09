"""Filter DOL H-1B LCA disclosure files (data/h1b/*.xlsx) down to the tracked
universe and write one tidy CSV: data/h1b/lca_universe.csv with
ticker, received_date, case_status, job_title, base_wage_annual, worksite_state.

Files are ~500k rows each; streamed with openpyxl read_only mode.
Column names shift slightly across fiscal years, so headers are looked up
case-insensitively by candidate lists.
"""
import csv
import glob
import os
import re
import sys

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
H1B_DIR = os.path.join(HERE, "..", "data", "h1b")

# uppercase employer-name regex -> ticker. Anchored where a bare word would
# over-match (APPLE, BLOCK, NOW), loose where filers use many legal entities
# (Amazon files as Amazon.com Services, Amazon Web Services, ...).
EMPLOYER_PATTERNS = [
    (r"\bAMAZON", "AMZN"), (r"\bMICROSOFT", "MSFT"), (r"\bGOOGLE", "GOOGL"),
    (r"\bMETA PLATFORMS|\bFACEBOOK", "META"), (r"^APPLE INC", "AAPL"),
    (r"\bNETFLIX", "NFLX"), (r"\bNVIDIA", "NVDA"),
    (r"\bSALESFORCE", "CRM"), (r"\bDATADOG", "DDOG"), (r"\bGITLAB", "GTLB"),
    (r"\bMONGODB", "MDB"), (r"\bTESLA", "TSLA"), (r"\bPALANTIR", "PLTR"),
    (r"\bROBLOX", "RBLX"),
    # semis + hardware
    (r"\bINTEL CORP", "INTC"), (r"\bADVANCED MICRO DEVICES", "AMD"),
    (r"\bQUALCOMM", "QCOM"), (r"\bBROADCOM", "AVGO"), (r"\bMICRON", "MU"),
    (r"\bTEXAS INSTRUMENTS", "TXN"), (r"\bCISCO", "CSCO"),
    (r"\bDELL\b", "DELL"), (r"\bINTERNATIONAL BUSINESS MACHINES", "IBM"),
    # enterprise software
    (r"\bORACLE", "ORCL"), (r"\bADOBE", "ADBE"), (r"\bSERVICENOW", "NOW"),
    (r"\bSNOWFLAKE", "SNOW"), (r"\bWORKDAY", "WDAY"), (r"\bINTUIT", "INTU"),
    (r"\bATLASSIAN", "TEAM"), (r"\bDOCUSIGN", "DOCU"), (r"\bTWILIO", "TWLO"),
    (r"\bOKTA", "OKTA"), (r"\bZOOM VIDEO", "ZM"),
    # security + infra
    (r"\bPALO ALTO NETWORKS", "PANW"), (r"\bCROWDSTRIKE", "CRWD"),
    (r"\bZSCALER", "ZS"), (r"\bCLOUDFLARE", "NET"),
    # consumer internet / marketplaces
    (r"\bUBER TECHNOLOGIES", "UBER"), (r"\bLYFT", "LYFT"),
    (r"\bAIRBNB", "ABNB"), (r"\bDOORDASH", "DASH"), (r"\bPINTEREST", "PINS"),
    (r"\bSNAP INC", "SNAP"), (r"\bEBAY", "EBAY"), (r"\bPAYPAL", "PYPL"),
    (r"\bEXPEDIA", "EXPE"), (r"\bBOOKING\.COM|\bBOOKING HOLDINGS", "BKNG"),
]

COLS = {
    "employer": ["EMPLOYER_NAME"],
    "received": ["RECEIVED_DATE", "CASE_SUBMITTED"],
    "status": ["CASE_STATUS"],
    "title": ["JOB_TITLE"],
    "wage_from": ["WAGE_RATE_OF_PAY_FROM", "WAGE_RATE_OF_PAY_FROM_1"],
    "wage_unit": ["WAGE_UNIT_OF_PAY", "WAGE_UNIT_OF_PAY_1"],
    "state": ["WORKSITE_STATE", "WORKSITE_STATE_1"],
    # occupation code — lets wage growth be measured within occupation, so a
    # shift in the mix of roles is not mistaken for a change in the price of labour
    "soc": ["SOC_CODE", "LCA_CASE_SOC_CODE"],
}

ANNUALIZE = {"YEAR": 1, "MONTH": 12, "BI-WEEKLY": 26, "WEEK": 52, "HOUR": 2080}


def find_columns(header):
    idx = {}
    up = [str(h).strip().upper() if h else "" for h in header]
    for key, candidates in COLS.items():
        for c in candidates:
            if c in up:
                idx[key] = up.index(c)
                break
    return idx


def annual_wage(val, unit):
    try:
        w = float(re.sub(r"[^\d.]", "", str(val)))
    except ValueError:
        return None
    mult = ANNUALIZE.get(str(unit).strip().upper())
    return w * mult if mult else None


def process(path, writer):
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    idx = find_columns(header)
    missing = [k for k in ("employer", "received", "status", "title") if k not in idx]
    if missing:
        print(f"{os.path.basename(path)}: missing columns {missing}, skipped")
        return 0
    pats = [(re.compile(p), t) for p, t in EMPLOYER_PATTERNS]
    kept = 0
    for row in rows:
        emp = row[idx["employer"]]
        if not emp:
            continue
        emp_up = str(emp).upper()
        ticker = next((t for rx, t in pats if rx.search(emp_up)), None)
        if not ticker:
            continue
        received = row[idx["received"]]
        wage = annual_wage(row[idx["wage_from"]], row[idx["wage_unit"]]) \
            if "wage_from" in idx and "wage_unit" in idx else None
        writer.writerow([
            ticker,
            str(received)[:10] if received else "",
            row[idx["status"]],
            str(row[idx["title"]] or "")[:80].replace("\n", " "),
            f"{wage:.0f}" if wage else "",
            row[idx["state"]] if "state" in idx else "",
            str(row[idx["soc"]] or "")[:10] if "soc" in idx else "",
        ])
        kept += 1
    wb.close()
    return kept


def main():
    out_path = os.path.join(H1B_DIR, "lca_universe.csv")
    with open(out_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ticker", "received_date", "case_status", "job_title",
                    "base_wage_annual", "worksite_state", "soc_code"])
        paths = sorted(glob.glob(os.path.join(H1B_DIR, "LCA_*.xlsx"))
                       + glob.glob(os.path.join(H1B_DIR, "H-1B_*.xlsx")))
        for path in paths:
            n = process(path, w)
            print(f"{os.path.basename(path)}: kept {n} rows", flush=True)
    print("wrote", out_path, flush=True)


if __name__ == "__main__":
    sys.exit(main())
