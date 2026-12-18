r"""DuoMind: preliminary structural audit of all SEC 10-K documents already downloaded.

Requires download_sec_filings.py and data/filings_all_2020_2025.json.
This audit checks local HTML availability, table counts and keyword hints.
It does NOT extract, validate or certify NIM/CET1 numbers.

PowerShell, from backend:
  .\.venv\Scripts\python.exe audit_sec_documents.py
"""

import csv
import html
import re
from pathlib import Path

from download_sec_filings import DOWNLOAD_DIR, ROOT, read_catalogue, valid_record

YEARS = range(2020, 2026)
BANKS = ("JPM", "BAC", "WFC", "C", "GS", "MS")
OUTPUT = ROOT / "data" / "sec_document_quality_audit_2020_2025.csv"

# Indicators are only text clues; values and periods are NOT verified here.
NIM = re.compile(
    r"\bnet\s+interest\s+(?:income\s*/\s*)?yield\b"
    r"|\bnet\s+yield\s+on\s+average\b"
    r"|\bnet\s+interest\s+margin\b",
    re.I,
)
CET1 = re.compile(r"\bcet\s*1\b|\bcommon\s+equity\s+tier\s*1\b", re.I)
TABLE = re.compile(rb"<table(?:\s|>)", re.I)
TAGS = re.compile(rb"<[^>]*>", re.S)


def quick_scan(path: Path) -> dict:
    if not path.is_file():
        return {"exists": False, "size_mb": 0.0, "tables": 0,
                "nim_hint": False, "cet1_hint": False}

    raw = path.read_bytes()
    count = len(TABLE.findall(raw))
    # Strip markup to avoid matching words that occur only in HTML/XBRL tags.
    text = TAGS.sub(b" ", raw).decode("utf-8", errors="replace")
    text = html.unescape(text)
    text = " ".join(text.split())

    return {
        "exists": True,
        "size_mb": round(len(raw) / 1_000_000, 2),
        "tables": count,
        "nim_hint": bool(NIM.search(text)),
        "cet1_hint": bool(CET1.search(text)),
    }


def audit_one(ticker: str, year: int, accession: str) -> dict:
    primary = DOWNLOAD_DIR / f"{ticker}_{year}_{accession.replace('-', '')}.html"
    pri = quick_scan(primary)

    # WFC 10-K often incorporates detailed financial statements via Exhibit 13.
    # These supplementary HTML files are already downloaded for FY2020-FY2025.
    supplement = (
        DOWNLOAD_DIR / f"WFC_{year}_exhibit13.html"
        if ticker == "WFC" and 2020 <= year <= 2025
        else None
    )
    extra = quick_scan(supplement) if supplement else None

    # A primary filing may incorporate financial statements by reference.
    # Prefer WFC Exhibit 13 for this text-only audit; this does NOT imply
    # any numeric NIM/CET1 value has been verified.
    needs_supplement = pri["size_mb"] < 1.0 or pri["tables"] < 15
    # For WFC, Exhibit 13 is the more complete financial statement source
    # even when the primary filing contains several dozen tables.
    choose_extra = bool(
        extra and extra["exists"]
        and (ticker == "WFC" or needs_supplement)
    )
    chosen = extra if choose_extra else pri

    if not pri["exists"]:
        state = "MISSING_PRIMARY"
    elif not chosen["exists"] or chosen["tables"] < 1:
        state = "REVIEW_REQUIRED_NO_TABLES"
    elif not chosen["nim_hint"] or not chosen["cet1_hint"]:
        state = "REVIEW_REQUIRED_INDICATOR_HINTS"
    else:
        state = "CANDIDATE_DOCUMENT_READY"

    return {
        "ticker": ticker, "year": year,
        "primary_exists": pri["exists"],
        "primary_size_mb": pri["size_mb"],
        "primary_tables": pri["tables"],
        "supplement_exists": bool(extra and extra["exists"]),
        "supplement_tables": extra["tables"] if extra else 0,
        "chosen_document": "EXHIBIT_13" if choose_extra else "PRIMARY_10K",
        "chosen_tables": chosen["tables"],
        "nim_keyword_hint": chosen["nim_hint"],
        "cet1_keyword_hint": chosen["cet1_hint"],
        "status": state,
        "chosen_local_path": str(supplement if choose_extra else primary),
    }


def main():
    catalogue = read_catalogue()
    index = {}
    for filing in catalogue:
        try:
            ticker, year, accession, _ = valid_record(filing)
        except ValueError:
            continue
        index[(ticker, year)] = accession

    results = []
    for bank in BANKS:
        for year in YEARS:
            accession = index.get((bank, year))
            if accession:
                row = audit_one(bank, year, accession)
            else:
                row = {"ticker": bank, "year": year, "status": "MISSING_CATALOGUE"}
            results.append(row)
            print(f"{bank} {year}: {row['status']}",
                  f"({row.get('chosen_document', 'n/a')},",
                  f"{row.get('chosen_tables', 0)} tables)")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "ticker", "year", "primary_exists", "primary_size_mb",
        "primary_tables", "supplement_exists", "supplement_tables",
        "chosen_document", "chosen_tables", "nim_keyword_hint",
        "cet1_keyword_hint", "status", "chosen_local_path",
    ]
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(results)

    ready = sum(r["status"] == "CANDIDATE_DOCUMENT_READY" for r in results)
    print(f"\nPotentially usable source documents: {ready}/{len(results)}")
    wfc_exhibits = sum(
        r.get("ticker") == "WFC"
        and r.get("chosen_document") == "EXHIBIT_13"
        for r in results
    )
    print(f"WFC Exhibit 13 selected: {wfc_exhibits}/6")
    print("This is NOT a numeric or structural NIM/CET1 validation.")
    print(f"CSV audit: {OUTPUT}")


if __name__ == "__main__":
    main()
