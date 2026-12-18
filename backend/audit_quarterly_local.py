"""Read-only inventory of cached SEC companyfacts; never downloads or changes data."""
from __future__ import annotations

import json
import re
from pathlib import Path
from quarterly import QUARTERLY_METRICS, extract_quarter

ROOT = Path(__file__).resolve().parent
BANKS = {"JPM": 19617, "BAC": 70858, "WFC": 72971, "C": 831001, "GS": 886982, "MS": 895421}


def inventory() -> dict:
    result = {}
    for ticker, cik in BANKS.items():
        path = ROOT / ".cache" / "sec_companyfacts" / f"CIK{cik:010d}.json"
        if not path.is_file():
            result[ticker] = {"status": "local_cache_missing", "metrics": {}}
            continue
        try:
            cf = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            result[ticker] = {"status": "local_cache_unreadable", "metrics": {}}
            continue
        metrics = {}
        for metric in QUARTERLY_METRICS:
            observed = {"reported": 0, "review_required": 0, "unavailable": 0}
            for year in range(2020, 2026):
                for quarter in (1, 2, 3, 4):
                    value = extract_quarter(cf, metric, year, quarter)
                    observed[value["quality_status"] if value else "unavailable"] += 1
            metrics[metric] = observed
        result[ticker] = {"status": "local_cache_present_not_independently_verified", "metrics": metrics}
    return result


def filing_inventory() -> dict:
    """Inventory local submission metadata separately from downloaded filing HTML."""
    result = {}
    submissions = ROOT / ".cache" / "sec_submissions"
    for ticker, cik in BANKS.items():
        periods = {}
        for path in submissions.glob(f"CIK{cik:010d}-submissions-*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                for form, report_date, accession in zip(data.get("form", []), data.get("reportDate", []), data.get("accessionNumber", [])):
                    if form in ("10-Q", "10-K") and report_date and "2020-01-01" <= report_date <= "2025-12-31":
                        periods.setdefault((report_date, form), set()).add(accession)
            except (OSError, ValueError, TypeError):
                continue
        annual_html = [p for p in (ROOT / ".cache" / "sec_filings_catalogue").glob(f"{ticker}_20*.html")
                       if re.fullmatch(rf"{ticker}_20\d{{2}}_\d{{18}}\.html", p.name)]
        result[ticker] = {"local_submission_10q_periods": len([p for p in periods if p[1] == "10-Q"]),
                          "local_submission_10k_periods": len([p for p in periods if p[1] == "10-K"]),
                          "local_catalogue_annual_html": len(annual_html),
                          "local_submission_periods": sorted([{"period_end": p[0], "form": p[1], "accessions": sorted(a)} for p, a in periods.items()], key=lambda p: p["period_end"])}
    return result


if __name__ == "__main__":
    print(json.dumps({"companyfacts": inventory(), "filings": filing_inventory()}, ensure_ascii=False, indent=2))
