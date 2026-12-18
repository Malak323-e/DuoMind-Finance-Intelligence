"""Read-only inspection of the two pilot 10-Qs using the existing iXBRL parser.

Candidate names are leads, not approved metrics or evidence of comparability.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from lxml import html

from duomind_analyst.xbrl import load_store
from quarterly import CONCEPTS
from quarterly_documents import cached_records, local_path

ROOT = Path(__file__).resolve().parent
PATTERN = re.compile(r"(?:average.*(?:assets|equity|interest)|(?:assets|equity).*average|"
                     r"(?:returnon|interestmargin|capitalratio|efficiencyratio)|"
                     r"(?:loan|lease|interest|creditloss|provision|revenue))", re.I)
RATIO_ROW = re.compile(r"return on (?:average )?(?:assets|equity|common equity)|net interest (?:margin|yield)|"
                       r"common equity tier 1|tier 1 capital ratio|total capital ratio|efficiency ratio", re.I)


def inspect(ticker: str) -> dict:
    record = cached_records(ticker).get((2025, 2))
    if not record or not local_path(record).is_file():
        return {"status": "filing_unavailable"}
    store = load_store(local_path(record), None)
    meta = store.meta
    expected_cik = {"JPM": 19617, "BAC": 70858}[ticker]
    identity_ok = (meta.period_end == "2025-06-30" and meta.doc_type == "10-Q"
                   and meta.cik is not None and meta.cik.isdigit() and int(meta.cik) == expected_cik)
    selected = []
    concepts = set(CONCEPTS.values())
    for fact in store.facts:
        name = fact.concept.split(":")[-1]
        if fact.period.end != "2025-06-30" or fact.dims or not (name in concepts or PATTERN.search(name)):
            continue
        selected.append({"concept": fact.concept, "value": str(fact.value), "unit": fact.unit,
                         "start": fact.period.start, "end": fact.period.end, "period_kind": fact.period.kind,
                         "context_id": fact.context_id, "fact_id": fact.fact_id,
                         "decimals": fact.decimals, "raw_text": fact.raw_text,
                         "conflict": store.conflict(fact.concept, fact.period.end, fact.dims)})
    target_concepts = {"us-gaap:InterestIncomeOperating", "us-gaap:Revenues",
                       "bac:FinancingReceivableExcludingAccruedInterestAndOffBalanceSheetLiabilityCreditLossProvisionReversal"}
    targets = {f["fact_id"]: f for f in selected if f["concept"] in target_concepts and f["fact_id"]}
    tree = html.parse(str(local_path(record)))
    if targets:
        for fact_id, fact in targets.items():
            matches = tree.xpath("//*[@id=$id]", id=fact_id)
            rows = matches[0].xpath("ancestor::tr[1]") if matches else []
            if rows:
                fact["table_row_excerpt"] = " ".join(rows[0].text_content().split())[:1800]
    ratio_rows = []
    for row in tree.xpath("//tr"):
        text = " ".join(row.text_content().split())
        if RATIO_ROW.search(text) and text not in ratio_rows:
            ratio_rows.append(text[:1000])
    return {"status": "candidates_only" if identity_ok else "identity_or_period_not_verified",
            "metadata": {"registrant": meta.registrant, "cik": meta.cik, "form": meta.doc_type,
                         "period_end": meta.period_end, "sha256": meta.sha256,
                         "accession": record["accession"], "official_url": record["url"]},
            "fact_count": len(store.facts), "skipped_count": store.skipped,
            "candidate_facts": selected,
            "ratio_row_candidates": ratio_rows[:40],
            "warning": "Faits candidats sans validation des définitions, tableaux ou comparabilité ; pas de substitution automatique."}


if __name__ == "__main__":
    result = {ticker: inspect(ticker) for ticker in ("JPM", "BAC")}
    output = ROOT.parent / "docs" / "audit_10q_pilote_2025q2.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for ticker, entry in result.items():
        print(f"{ticker}: {entry['status']}, {len(entry.get('candidate_facts', []))} faits candidats, "
              f"{entry.get('skipped_count', 'inconnu')} faits ignorés")
