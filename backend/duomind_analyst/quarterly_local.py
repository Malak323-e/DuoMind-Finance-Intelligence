"""Conservative reusable reader for validated local 10-Q iXBRL facts.

Only exact, explicitly configured US-GAAP concepts are used here; extension
names are candidates until documented separately. This is not certification.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from lxml import etree
from download_sec_filings import sha256_file
from quarterly_documents import BANKS, load_progress, local_path
from .xbrl import load_store

ENDS = {1: ((1, 1), (3, 31)), 2: ((4, 1), (6, 30)), 3: ((7, 1), (9, 30))}


@lru_cache(maxsize=6)
def _store(path: str, digest: str):
    return load_store(Path(path), None)


@lru_cache(maxsize=6)
def _context_entities(path: str, digest: str) -> dict[str, str]:
    parser = etree.XMLParser(huge_tree=True, recover=True, resolve_entities=False, no_network=True)
    root = etree.parse(path, parser).getroot()
    ns = "{http://www.xbrl.org/2003/instance}"
    result = {}
    for context in root.iter(ns + "context"):
        identifier = context.findtext(ns + "entity/" + ns + "identifier")
        if context.get("id") and identifier:
            result[context.get("id")] = identifier.strip()
    return result


def exact_quarter(ticker: str, year: int, quarter: int, concept: str, kind: str) -> dict | None:
    if ticker not in BANKS or quarter not in ENDS or not 2020 <= year <= 2025:
        return None
    if kind not in {"instant", "flow"} or not concept.startswith("us-gaap:"):
        return None
    start = date(year, *ENDS[quarter][0]).isoformat()
    end = date(year, *ENDS[quarter][1]).isoformat()
    try:
        entry = load_progress()["documents"].get(f"{ticker}-{year}-Q{quarter}")
        if not entry or entry.get("status") != "validated" or entry.get("end") != end:
            return None
        path = local_path(entry)
        if not path.is_file() or path.is_symlink():
            return None
        digest = entry.get("sha256")
        if not digest or sha256_file(path) != digest:
            return None
        store = _store(str(path), digest)
        if (store.meta.sha256 != digest or store.meta.doc_type != "10-Q" or store.meta.period_end != end
            or not store.meta.cik or int(store.meta.cik) != BANKS[ticker]["cik"]
            or store.conflict(concept, end)):
            return None
        facts = [f for f in store.find(concept, end=end, kind="instant" if kind == "instant" else "quarter", dims=())
                 if f.unit == "iso4217:USD" and f.period.start == (None if kind == "instant" else start)]
        if not facts or len({f.value for f in facts}) != 1:
            return None
        fact = facts[0]
        context_cik = _context_entities(str(path), digest).get(fact.context_id, "")
        if not context_cik.isdigit() or int(context_cik) != BANKS[ticker]["cik"]:
            return None
        value = fact.value
        if value != value.to_integral_value():
            return None
        return {"value": int(value), "billions": round(float(value) / 1e9, 3), "unit": "USD",
                "method": "reported_ixbrl_10q", "concept": concept,
                "period_start": None if kind == "instant" else start, "period_end": end,
                "quality_status": "reported", "warning": "Extraction iXBRL automatique ; périmètre et comparabilité restent à vérifier.",
                "sources": [{"form": "10-Q", "accession_number": entry["accession"], "filed": entry["filed"],
                             "period_start": None if kind == "instant" else start, "period_end": end,
                             "concept": concept, "context_id": fact.context_id, "fact_id": fact.fact_id,
                             "document": path.name, "sha256": digest, "official_url": entry["url"]}]}
    except (OSError, ValueError, TypeError, KeyError):
        return None
