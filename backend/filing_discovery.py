"""DuoMind — discover original annual 10-K filings for US financial firms.

Run from backend/: python filing_discovery.py --bank ALL --start-year 2020 --end-year 2025
Uses SEC submissions metadata; DOES NOT download or verify financial metrics.
"""

import argparse
import asyncio
import csv
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path, PureWindowsPath

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
CACHE_DIR = ROOT / ".cache" / "sec_submissions"
OUTPUT_DIR = ROOT / "data"
BANKS = {
    "JPM": {"name": "JPMorgan Chase", "cik": 19617},
    "BAC": {"name": "Bank of America", "cik": 70858},
    "WFC": {"name": "Wells Fargo", "cik": 72971},
    "C": {"name": "Citigroup", "cik": 831001},
    "GS": {"name": "Goldman Sachs", "cik": 886982},
    "MS": {"name": "Morgan Stanley", "cik": 895421},
}


def local_audit_path(value: str | None, root: Path = ROOT) -> Path | None:
    """Resolve a copied audit reference inside this backend without opening the old path."""
    if not value or not value.strip():
        return None
    value = value.strip()
    path = Path(value.replace("\\", "/"))
    parts = PureWindowsPath(value).parts
    if path.is_absolute() or PureWindowsPath(value).anchor:
        cache_index = next((index for index, part in enumerate(parts) if part.lower() == ".cache"), None)
        if cache_index is None:
            return None
        path = Path(*parts[cache_index:])
    root = root.resolve()
    candidate = (root / path).resolve()
    return candidate if candidate.is_relative_to(root) else None


def filing_rows(columns: dict):
    """Turn SEC's parallel arrays into row dictionaries, keeping only valid 10-Ks."""
    names = ("form", "accessionNumber", "filingDate", "reportDate", "primaryDocument")
    if not all(isinstance(columns.get(name), list) for name in names):
        raise ValueError("Unexpected SEC filings JSON columns")
    size = len(columns["form"])
    if any(len(columns[name]) != size for name in names):
        raise ValueError("SEC filings arrays have inconsistent lengths")
    for i in range(size):
        if columns["form"][i] == "10-K":  # original 10-K, not 10-K/A
            yield {name: columns[name][i] for name in names}


def intersects_dates(info: dict, first: int, last: int) -> bool:
    """Older submission files are grouped by *filing* date, not report year."""
    try:
        return info["filingTo"] >= f"{first}-01-01" and info["filingFrom"] <= f"{last + 1}-12-31"
    except (KeyError, TypeError):
        return True


async def get_sec_json(client: httpx.AsyncClient, url: str, cache_path: Path, refresh: bool):
    if cache_path.is_file() and not refresh:
        return json.loads(cache_path.read_text(encoding="utf-8"))

    for attempt in range(3):
        # Sequential requests and deliberate gap, comfortably below SEC limits.
        await asyncio.sleep(0.4)
        response = await client.get(url)
        if response.status_code in (429, 500, 502, 503, 504):
            if attempt < 2:
                await asyncio.sleep(2 ** (attempt + 1))
                continue
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError(f"Unexpected SEC response type for {url}")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload), encoding="utf-8")
        return payload
    raise RuntimeError(f"Unable to retrieve SEC JSON: {url}")


async def discover_bank(client, ticker: str, first: int, last: int, refresh: bool):
    company = BANKS[ticker]
    cik = company["cik"]
    url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
    base = await get_sec_json(client, url, CACHE_DIR / f"CIK{cik:010d}.json", refresh)

    history = list(filing_rows(base.get("filings", {}).get("recent", {})))
    for file_info in base.get("filings", {}).get("files", []):
        if not intersects_dates(file_info, first, last):
            continue
        filename = file_info.get("name", "")
        if not re.fullmatch(r"CIK\d{10}-submissions-\d+\.json", filename):
            raise ValueError(f"Unexpected SEC continuation filename: {filename!r}")
        older = await get_sec_json(
            client,
            f"https://data.sec.gov/submissions/{filename}",
            CACHE_DIR / filename,
            refresh,
        )
        history.extend(filing_rows(older))

    by_year = {}
    for item in history:
        try:
            year = date.fromisoformat(item["reportDate"]).year
            date.fromisoformat(item["filingDate"])
            accession = item["accessionNumber"]
            primary_doc = item["primaryDocument"]
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", primary_doc):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        if not first <= year <= last:
            continue
        by_year.setdefault(year, []).append(item)

    rows = []
    for year in range(first, last + 1):
        matches = sorted(
            by_year.get(year, []),
            key=lambda x: (x["filingDate"], x["accessionNumber"]),
        )
        entry = {
            "ticker": ticker,
            "company": base.get("name") or company["name"],
            "cik": cik,
            "fiscal_year": year,
            "status": "found" if matches else "missing",
            "form": "10-K" if matches else None,
            "filing_date": None,
            "period_end": None,
            "accession_number": None,
            "document_url": None,
            "source_api": url,
            "matching_filings": len(matches),
        }
        if matches:
            selected = matches[0]  # earliest regular 10-K for this report period
            accession = selected["accessionNumber"]
            entry.update(
                filing_date=selected["filingDate"],
                period_end=selected["reportDate"],
                accession_number=accession,
                document_url=(
                    f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                    f"{accession.replace('-', '')}/{selected['primaryDocument']}"
                ),
            )
        rows.append(entry)
    return rows


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bank", choices=["ALL", *BANKS], default="ALL")
    parser.add_argument("--start-year", type=int, default=2020)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    if not 1995 <= args.start_year <= args.end_year <= 2025:
        parser.error("Choose a valid year interval ending by 2025")

    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "example.com" in user_agent.lower() or "@" not in user_agent:
        parser.error("Add an identifiable SEC_USER_AGENT with contact email to backend/.env")

    bank_list = list(BANKS) if args.bank == "ALL" else [args.bank]
    output = []
    failures = []
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=45,
        headers={"User-Agent": user_agent, "Accept": "application/json"},
    ) as client:
        for ticker in bank_list:
            try:
                rows = await discover_bank(client, ticker, args.start_year, args.end_year, args.refresh)
                output.extend(rows)
                found = sum(row["status"] == "found" for row in rows)
                print(f"{ticker}: {found}/{len(rows)} original 10-K reports found")
            except (httpx.HTTPError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
                failures.append((ticker, str(exc)))
                print(f"{ticker}: ERROR {exc}")

    if not output:
        raise SystemExit("No SEC metadata retrieved; check your SEC_USER_AGENT and network")

    OUTPUT_DIR.mkdir(exist_ok=True)
    suffix = "all" if args.bank == "ALL" else args.bank.lower()
    prefix = f"filings_{suffix}_{args.start_year}_{args.end_year}"
    json_path = OUTPUT_DIR / f"{prefix}.json"
    csv_path = OUTPUT_DIR / f"{prefix}.csv"
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "SEC submissions API; original 10-K; reportDate -> fiscal year",
        "filings": output,
        "errors": [{"ticker": ticker, "error": error} for ticker, error in failures],
    }
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)

    found = sum(row["status"] == "found" for row in output)
    print(f"\nFound {found}/{len(output)} bank-year filings")
    print(f"JSON: {json_path}\nCSV:  {csv_path}")
    if failures:
        raise SystemExit(f"Incomplete discovery: {len(failures)} bank(s) failed")


if __name__ == "__main__":
    asyncio.run(main())
