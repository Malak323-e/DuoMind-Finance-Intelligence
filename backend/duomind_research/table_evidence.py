"""Conservative, read-only SEC table evidence for a narrow annual NII case.

Never fetches SEC, recalculates ratios, or writes data. A value is emitted only
when an indexed SEC passage contains a full annual-column header, an explicit
"in millions" unit and an unambiguous NII row/column intersection.

In particular, a 2026 *outlook* in a 2025 10-K is not a 2025 result.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .agents import Evidence

HEADER = re.compile(
    r"\byear\s+ended\s+december\s+31\s*,?\s*"
    r"\(\s*in\s+millions\s*,?\s*except\s+rates\s*\)\s*"
    r"(?P<years>20\d{2}\s+20\d{2}\s+20\d{2})\b",
    re.I,
)
# Quotes must remain a CONTIGUOUS substring of the original SEC chunk.
ROWS = {
    "reported": re.compile(
        r"net\s+interest\s+income\b[^\d]{0,50}?\breported\b[^\d]{0,24}?"
        + r"\$\s*(?P<v1>\d{1,3}(?:,\d{3})+)\s*"
        + r"\$\s*(?P<v2>\d{1,3}(?:,\d{3})+)\s*"
        + r"\$\s*(?P<v3>\d{1,3}(?:,\d{3})+)", re.I),
    "managed": re.compile(
        r"net\s+interest\s+income\s*[^\d]{0,35}?managed\s+basis\s*"
        + r"\$\s*(?P<v1>\d{1,3}(?:,\d{3})+)\s*"
        + r"\$\s*(?P<v2>\d{1,3}(?:,\d{3})+)\s*"
        + r"\$\s*(?P<v3>\d{1,3}(?:,\d{3})+)", re.I),
}
# Keep this self-contained. No LLM is ever allowed to choose a table column.


@dataclass(frozen=True)
class DocumentaryFact:
    source_id: str
    bank: str
    year: int
    metric: str
    basis: str
    value_millions_usd: Decimal
    quote: str


def _single_fact(source: Evidence, year: int, basis: str) -> DocumentaryFact | None:
    if source.year != year or source.doc_type not in ("10-K", "EX-13"):
        return None
    text = source.excerpt
    matches: list[DocumentaryFact] = []
    for header in HEADER.finditer(text):
        years = [int(value) for value in header.group("years").split()]
        if years.count(year) != 1 or not years == sorted(years, reverse=True):
            continue
        # Search only following 550 characters. No nearby 'outlook' or 2026 forecasts.
        local_end = min(len(text), header.end() + 550)
        candidate = ROWS[basis].search(text, header.end(), local_end)
        if candidate is None:
            continue
        # Confirm a reported/managed NII row and preserve all three column values.
        number = candidate.group(f"v{years.index(year) + 1}")
        value = Decimal(number.replace(",", ""))
        if value <= 0:
            continue
        raw_quote = text[header.start():candidate.end()]
        if len(raw_quote) > 900:
            continue
        # Reject if intervening prose suggests a second table or an unrelated section.
        middle = text[header.end():candidate.start()]
        if re.search(r"\b(outlook|forecast|expects|projected|2026 guidance)\b", middle, re.I):
            continue
        matches.append(DocumentaryFact(source.source_id, source.bank, year,
                                        "net_interest_income", basis, value, raw_quote))
    if not matches:
        return None
    # No silent tie-breaking among ambiguous, conflicting tables.
    if len({item.value_millions_usd for item in matches}) != 1:
        return None
    return matches[0]


def find_nii_fact(evidences: Iterable[Evidence], bank: str | None, year: int | None,
                  question: str) -> DocumentaryFact | None:
    if not bank or not year:
        return None
    q = question.casefold()
    if not ("net interest income" in q or re.search(r"\bnii\b", q)):
        return None
    # A single annual reported/managed fact cannot answer a forecast,
    # multi-period comparison, quarterly question, or ex-Markets definition.
    if re.search(r"\b(excluding markets|ex.markets|quarterly|quarter|forecast|outlook|predict|projection|estimate|compared|versus|vs\.?|growth|change|difference|differential)\b|trimestr|\b(pourquoi|why|driv(?:e|es|en))\b", q):
        return None
    if any(y != year for y in (int(x) for x in re.findall(r"\b20\d{2}\b", q))):
        return None
    # Respect explicit basis requests. Default to the as-reported NII, not managed/FTE.
    managed = bool(re.search(r"\bmanaged\b|fully.taxable.equivalent|\bfte\b", q))
    reported = bool(re.search(r"\breported\b|\bas.reported\b", q))
    if managed and reported:
        return None  # comparison needs a more explicit two-basis response
    basis = "managed" if managed else "reported"
    found = [_single_fact(e, year, basis) for e in evidences if e.bank == bank]
    found = [item for item in found if item is not None]
    if not found or len({item.value_millions_usd for item in found}) != 1:
        return None
    return found[0]


def factual_text(fact: DocumentaryFact) -> str:
    label = "reported" if fact.basis == "reported" else "managed basis"
    amount = format(int(fact.value_millions_usd), ",")
    return (f"Le net interest income ({label}) de {fact.bank} pour {fact.year} "
            f"est de {amount} millions de dollars selon le tableau SEC.")
