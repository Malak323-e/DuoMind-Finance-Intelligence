"""Compare both existing readers on cached Company Facts, without changing values."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from duomind_analyst.catalog import METRICS
from duomind_analyst.sources import CompanyFactsSource, Unavailable
from quarterly import extract_quarter
from quarterly_documents import BANKS

ROOT = Path(__file__).resolve().parent
METRIC_KEYS = ("total_assets", "total_liabilities", "net_income")


def inventory() -> list[dict]:
    rows = []
    for bank, info in BANKS.items():
        path = ROOT / ".cache" / "sec_companyfacts" / f"CIK{info['cik']:010d}.json"
        if not path.is_file():
            continue
        cf = json.loads(path.read_text(encoding="utf-8"))
        reader = CompanyFactsSource(lambda _: cf)
        for year in range(2020, 2026):
            for quarter in range(1, 5):
                for metric in METRIC_KEYS:
                    dashboard = extract_quarter(cf, metric, year, quarter)
                    try:
                        analyst = reader.quarter(bank, year, quarter, METRICS[metric])
                    except Unavailable:
                        analyst = None
                    a = str(analyst.value) if analyst else ""
                    d = str(dashboard["value"]) if dashboard else ""
                    status = "equal" if a and d and analyst.value == dashboard["value"] else "different" if a and d else "unavailable"
                    rows.append({"bank": bank, "year": year, "quarter": quarter, "metric": metric,
                                 "status": status, "dashboard_value": d, "analyst_value": a,
                                 "dashboard_method": dashboard["method"] if dashboard else "",
                                 "analyst_method": analyst.method if analyst else "",
                                 "dashboard_accessions": ";".join(s["accession_number"] for s in dashboard["sources"]) if dashboard else "",
                                 "analyst_accession": str(analyst.source.get("accession_number") or analyst.source.get("inputs") or "") if analyst else ""})
    return rows


if __name__ == "__main__":
    rows = inventory()
    path = ROOT.parent / "docs" / "diagnostic_lecteurs_trimestriels.csv"
    if not rows:
        raise SystemExit("Aucun cache Company Facts local ; aucun résultat supposé.")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} observations : {path}")
