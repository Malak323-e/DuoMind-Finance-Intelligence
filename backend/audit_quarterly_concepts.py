"""Inventory exact and unvalidated candidate concepts from validated 10-Qs.

This does not establish accounting equivalence and never modifies SEC files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from download_sec_filings import sha256_file
from duomind_analyst.xbrl import load_store
from quarterly import CONCEPTS
from quarterly_documents import load_progress, local_path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "docs" / "dictionnaire_trimestriel_candidats.json"
PATTERNS = {
    "net_loans": r"loans?.*(net|receivable)|receivable.*(loan|lease)",
    "interest_income": r"interest.*income|income.*interest",
    "interest_expense": r"interest.*expense|expense.*interest",
    "net_interest_income": r"interestincomeexpensenet|netinterestincome",
    "revenue_net_of_interest": r"revenues?|totalincome",
    "provision": r"provision.*(?:loss|credit)|(?:loss|credit).*provision",
    "average_assets": r"average.*assets|assets.*average",
    "average_equity": r"average.*equity|equity.*average",
    "nim": r"netinterestmargin|netinterestyield",
    "roa": r"returnon(?:average)?assets",
    "roe": r"returnon(?:average)?(?:common)?equity",
    "cet1": r"commonequitytierone|commonequitytier1|cet1",
    "tier1": r"tieronecapitalratio|tier1capitalratio",
    "total_capital": r"totalcapitalratio",
    "efficiency": r"efficiencyratio",
    "loan_to_deposit": r"loans?to(?:total)?deposits?",
}
REGEX = {name: re.compile(pattern, re.I) for name, pattern in PATTERNS.items()}


def main() -> None:
    progress = load_progress()["documents"]
    results = {}
    errors = []
    for key, entry in sorted(progress.items()):
        if entry.get("status") != "validated":
            continue
        try:
            path = local_path(entry)
            if path.is_symlink() or sha256_file(path) != entry["sha256"]:
                raise ValueError("Empreinte incorrecte")
            store = load_store(path, None)
            if store.meta.sha256 != entry["sha256"] or store.meta.period_end != entry["end"]:
                raise ValueError("Période ou empreinte différente")
            for fact in store.facts:
                if fact.period.end != entry["end"] or fact.dims:
                    continue
                for metric, pattern in REGEX.items():
                    if not pattern.search(fact.concept):
                        continue
                    exact = fact.concept == f"us-gaap:{CONCEPTS.get(metric)}"
                    ident = (entry["ticker"], metric, fact.concept, fact.unit, fact.period.kind)
                    item = results.setdefault(ident, {"bank": entry["ticker"], "metric_candidate": metric,
                        "concept": fact.concept, "unit": fact.unit, "period_kind": fact.period.kind,
                        "classification": "configured_exact" if exact else "candidate_non_validated",
                        "documents": [], "sample": {"accession": entry["accession"], "url": entry["url"],
                            "sha256": entry["sha256"], "context_id": fact.context_id, "fact_id": fact.fact_id}})
                    if key not in item["documents"]:
                        item["documents"].append(key)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append({"document": key, "error": str(exc)})
        print(key, flush=True)
    payload = {"warning": "Candidate names are not approved equivalences or ratio values; review source contexts and definitions.",
               "documents_inspected": len(progress) - len(errors), "errors": errors,
               "concepts": sorted(results.values(), key=lambda row: (row["bank"], row["metric_candidate"], row["concept"]))}
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT}: {len(results)} concept candidates; {len(errors)} errors.", flush=True)


if __name__ == "__main__":
    main()
