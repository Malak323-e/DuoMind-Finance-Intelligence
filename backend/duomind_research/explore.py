"""Resolve the scope and vocabulary of a guided SEC search without guessing facts."""
from __future__ import annotations

from dataclasses import dataclass
import re

from duomind_analyst.planner import _find_entities, normalize

from .indexer import BANKS, YEARS
from .risk_topics import RISK_TERMS


# Only explicit aliases and reviewed spelling corrections. Names and periods are never fuzzed.
SPELLINGS = {
    "risuqe": "risque", "risqe": "risque", "riqsue": "risque", "riks": "risk",
    "credti": "credit", "credt": "credit", "liqudite": "liquidite", "liquidte": "liquidite",
    "liqudity": "liquidity", "cybersecurte": "cybersecurite", "profitalibity": "profitability",
    "rentabilte": "rentabilite", "cte1": "cet1",
}

# The first phrase is the canonical retrieval term. Alternate phrases are literal SEC terminology.
TOPICS = {
    "credit": (RISK_TERMS["credit"], r"(?:risques? (?:de )?credit|credit risks?)"),
    "liquidity": (RISK_TERMS["liquidity"], r"(?:risques? (?:de |lie a la )?liquidite|liquidity risks?)"),
    "market": (RISK_TERMS["market"], r"(?:risques? (?:de |du )?marche|market risks?)"),
    "operational": (RISK_TERMS["operational"], r"(?:risques? operationnels?|operational risks?)"),
    "cybersecurity": (RISK_TERMS["cybersecurity"], r"(?:risques? (?:de )?cybersecurite|cybersecurite|cybersecurity(?: risks?)?|cyber risks?)"),
    "regulatory": (RISK_TERMS["regulatory"], r"(?:risques? reglementaires?|regulatory risks?)"),
    "interest_rate": (RISK_TERMS["interest_rate"], r"(?:risques? (?:de )?taux d'interet|interest rate risks?)"),
    "cet1": (("common equity tier 1", "cet1"), r"(?:cet\s*1|common equity tier (?:1|one)|fonds propres de base de categorie 1)"),
    "capital": (("capital adequacy", "capital ratios", "risk-based capital"), r"(?:adequation des fonds propres|capital (?:and|et) (?:solvency|solvabilite)|solvency|solvabilite|capital adequacy|capital ratios?)"),
    "profitability": (("profitability", "return on equity", "return on assets"), r"(?:profitability|rentabilite)"),
    "performance": (("financial performance", "results of operations", "net income"), r"(?:financial performance|performances? financieres?|resultats? financiers?)"),
    "nim": (("net interest margin", "net yield on interest-earning assets"), r"(?:nim|net interest margin|marge nette d'interets?)"),
    "nii": (("net interest income",), r"(?:nii|net interest income|revenus? nets? d'interets?|produits? nets? d'interets?)"),
    "net_income": (("net income",), r"(?:net income|resultat net|benefice net)"),
}
RISK_TOPICS = frozenset(RISK_TERMS) - {"capital"}
FRAMING_WORDS = frozenset("""
    que quoi quel quels quelle quelles que dit disent quelest parle sur dans du de des concernant ses son leurs
    rapport rapports annuel annuels annuelle trimestriel trimestriels sec edgar recherche cherche donnees banque banques
    indique mentions mentionne mentionnent extrait passages trouve trouver est sont peux peut vous nous tu me je
    peux-tu parler parle parle-t-il presente presentation explique expliquer contenu information informations
    what which does do did is are was were the a an in for and its report reports reported reporting disclose discloses
    says say about mention mentions show search find annual quarterly document documents data filing filings can you please
    of on or et ou le la les l d en au aux who why regarding how to where from with cote quelle be tell s t it
    jpmorganchase jpmorgan chase jpm bac bank america wells fargo wfc c citi citigroup goldman sachs gs morgan stanley ms
    risques risk risks aspects principaux principales general generally important main factors fois
""".split())
YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
QUARTER = re.compile(r"\b[qt]\s*([0-9])(?=\b|fy\b|fy20\d\d)")
SECTION = re.compile(r"\b(?:dans (?:la|le) (?:section|rubrique)|in (?:the )?section|item\s+\d|part(?:ie)?\s+i{1,3}\b)")
NAMED_SUBJECT = re.compile(r"^(?:que dit ((?!(?:le|la|les|un|une)\b)[\w .&-]+?) (?:sur|concernant)\b|what (?:does|did) ((?!(?:the|a|an|it)\b)[\w .&-]+?) (?:say|report|disclose|mention)\b)")


@dataclass(frozen=True)
class Scope:
    bank: str | None
    year: int | None
    report: str
    quarter: int | None
    mode: str


@dataclass(frozen=True)
class GuidedQuery:
    question: str
    phrases: tuple[str, ...]
    scope: Scope
    topic: str | None = None
    risk: bool = False
    wants_value: bool = False
    clarification: str | None = None


def prepare(question: str, scope: Scope) -> GuidedQuery:
    plain = normalize(question.replace("’", "'").replace("œ", "oe"))
    corrected = re.sub(r"\b[\w]+\b", lambda m: SPELLINGS.get(m[0], m[0]), plain)
    normalized = question.strip()
    topics = [(name, terms, pattern) for name, (terms, pattern) in TOPICS.items()
              if re.search(rf"\b{pattern}\b", corrected)]
    # A reported ratio may be called both by its acronym and its full name.
    for _, terms, pattern in topics:
        normalized = re.sub(rf"\b{pattern}\b", terms[0], corrected if normalized == question.strip() else normalized)
    banks = _find_entities(re.sub(r"\bc(?=['’])", "ce", question, flags=re.I))
    years = set(int(y) for y in YEAR.findall(plain))
    quarters = set(int(q) for q in QUARTER.findall(plain))
    reports = set()
    if quarters or re.search(r"\b10\s*-?\s*q\b|\bquarter(?:ly)?\b|\btrimestre\b", plain):
        reports.add("10-Q")
    if re.search(r"\b10\s*-?\s*k\b", plain):
        reports.add("10-K")
    if re.search(r"\bex\s*-?\s*13\b", plain):
        reports.add("EX-13")
    report_text = next(iter(reports)) if len(reports) == 1 else None
    bank = scope.bank or (banks[0] if len(banks) == 1 else None)
    year = scope.year or (next(iter(years)) if len(years) == 1 else None)
    report = scope.report
    if report == "auto" or (report == "annual" and report_text in {"10-K", "EX-13"}):
        report = report_text or "annual"
    quarter = scope.quarter or (next(iter(quarters)) if len(quarters) == 1 else None)
    effective = Scope(bank, year, report, quarter if report == "10-Q" else None, scope.mode)

    def clarify(code: str) -> GuidedQuery:
        return GuidedQuery(normalized, (), effective, clarification=code)

    if (len(banks) > 1 or re.search(r"\bmorgan\b", plain) and not re.search(r"\b(?:j\.?\s*p\.?\s*morgan|morgan stanley)\b", plain)):
        return clarify("bank_ambiguous")
    if not banks and NAMED_SUBJECT.search(plain):
        return clarify("bank_not_identified")
    if scope.bank and banks and scope.bank != banks[0]:
        return clarify("bank_conflict")
    if len(years) > 1 or (scope.year and years and scope.year not in years):
        return clarify("year_conflict")
    if (bank and bank not in BANKS) or (year and year not in YEARS):
        return clarify("outside_corpus")
    if len(reports) > 1 or (report_text and report_text != report):
        return clarify("report_conflict")
    if len(quarters) > 1 or (scope.quarter and quarters and scope.quarter not in quarters):
        return clarify("quarter_conflict")
    if report == "10-Q" and (not bank or not year or quarter not in (1, 2, 3)):
        return clarify("quarter_required")
    if report == "10-Q" and SECTION.search(plain):
        return clarify("section_unsupported")
    if report == "10-Q" and scope.mode == "agentic":
        return clarify("quarterly_documentary_only")
    if len(topics) > 1:
        return clarify("topic_ambiguous")
    if topics:
        name, terms, _ = topics[0]
        wants_value = bool(re.search(r"\b(?:combien|quel est le ratio|quelle est la valeur|valeur du|what (?:is|was) the (?:[a-z0-9]+ )?ratio|how much|value of)\b", plain)
                           or (bank and year and re.search(r"\b(?:quel est le (?:cet\s*1|nim|nii|resultat net)|what (?:is|was) the (?:cet\s*1|nim|nii|net income))\b", corrected)))
        return GuidedQuery(normalized, terms, effective, name, name in RISK_TOPICS, wants_value)

    # A deliberate unmatched topic may yield zero results. Generic words and a
    # filing identifier alone must not turn into a broad full-text request.
    keywords = tuple(word for word in re.findall(r"[a-z][a-z0-9]*", corrected)
                     if word not in FRAMING_WORDS and len(word) > 2 and not re.fullmatch(r"fy20\d\d", word))
    if not keywords:
        return clarify("topic_required")
    return GuidedQuery(normalized, (" ".join(keywords),), effective)
