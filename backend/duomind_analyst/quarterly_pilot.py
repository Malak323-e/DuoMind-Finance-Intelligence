"""Three document-specific 10-Q mappings, limited to independently inspected rows.

An exact document hash, SEC identity, context and standalone period are mandatory.
This does not establish inter-bank comparability or approve other periods.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from download_sec_filings import sha256_file
from quarterly_documents import cached_records, local_path
from .xbrl import load_store
from .quarterly_local import _context_entities

APPROVED = {
    ("JPM", "interest_income"): ("0000019617-25-000615", "ba49a4984086a6756d9924694036230baa048dbcfe1913a25550f9f9635b77f1", "us-gaap:InterestIncomeOperating", "c-13", "f-97"),
    ("BAC", "revenue_net_of_interest"): ("0000070858-25-000268", "6e607c2c1ce2eaac7cea50a53f0bbe575676dcebbc69c187ed5c6db4baece103", "us-gaap:Revenues", "c-22", "f-112"),
    ("BAC", "provision"): ("0000070858-25-000268", "6e607c2c1ce2eaac7cea50a53f0bbe575676dcebbc69c187ed5c6db4baece103", "bac:FinancingReceivableExcludingAccruedInterestAndOffBalanceSheetLiabilityCreditLossProvisionReversal", "c-22", "f-116"),
}


@lru_cache(maxsize=2)
def _store(path: str, digest: str):
    return load_store(Path(path), None)


def extract_pilot(ticker: str | None, metric: str, year: int, quarter: int) -> dict | None:
    spec = APPROVED.get((ticker, metric))
    if not spec or (year, quarter) != (2025, 2):
        return None
    accession, digest, concept, context, fact_id = spec
    try:
        record = cached_records(ticker).get((year, quarter))
        if not record or record["accession"] != accession:
            return None
        path = local_path(record)
        if not path.is_file() or path.is_symlink() or sha256_file(path) != digest:
            return None
        store = _store(str(path), digest)
        if (store.meta.sha256 != digest or store.meta.doc_type != "10-Q" or store.meta.period_end != "2025-06-30"
            or not store.meta.cik or int(store.meta.cik) != {"JPM": 19617, "BAC": 70858}[ticker]
            or store.conflict(concept, "2025-06-30")):
            return None
        matches = [f for f in store.find(concept, end="2025-06-30", kind="quarter", dims=())
                   if f.unit == "iso4217:USD" and f.period.start == "2025-04-01"
                   and f.context_id == context and f.fact_id == fact_id]
        if len(matches) != 1:
            return None
        context_cik = _context_entities(str(path), digest).get(context, "")
        if not context_cik.isdigit() or int(context_cik) != {"JPM": 19617, "BAC": 70858}[ticker]:
            return None
        value = matches[0].value
        if value != value.to_integral_value():
            return None
        return {"value": int(value), "billions": round(float(value) / 1e9, 3), "unit": "USD",
                "method": "reported_ixbrl_10q", "concept": concept,
                "period_start": "2025-04-01", "period_end": "2025-06-30", "quality_status": "reported",
                "warning": "Ligne publiée vérifiée dans le document pilote ; comparabilité entre banques non certifiée.",
                "sources": [{"form": "10-Q", "accession_number": accession, "filed": record["filed"],
                             "period_start": "2025-04-01", "period_end": "2025-06-30", "concept": concept,
                             "context_id": context, "fact_id": fact_id, "sha256": digest, "official_url": record["url"]}]}
    except (OSError, ValueError, TypeError, KeyError):
        return None
