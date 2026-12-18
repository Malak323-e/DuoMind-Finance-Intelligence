"""PlannerAgent déterministe : question libre -> plan structuré (entités, métriques, périodes).

Pas de LLM : le plan doit être reproductible et auditable. Ce qui n'est pas compris est
signalé par une demande de précision, jamais deviné.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .catalog import ALL_GROUP_WORDS, ENTITIES, METRICS, OVERVIEW, PROFITABILITY, YEARS

MAX_ENTITIES, MAX_PERIODS, MAX_METRICS = 6, 6, 8
TREND_WORDS = ("evolution", "tendance", "trend", "croissance", "growth", "over time", "au fil", "depuis",
               "progression", "historique", "trajectoire")
EXPLAIN_WORDS = ("pourquoi", "why", "explique", "expliquer", "explain", "facteurs", "drivers", "raisons",
                 "comment expliquer", "causes")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", text.lower().replace("\u2019", "'")).strip()


def fold(text: str) -> str:
    """Minuscules sans accents, longueur identique au texte d'origine (positions comparables)."""
    out = []
    for ch in text.replace("\u2019", "'"):
        base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        out.append((base[:1] or " ").lower() if ord(base[:1] or " ") < 128 else " ")
    return "".join(out)


@dataclass
class Plan:
    question: str
    tickers: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    years: list[int] = field(default_factory=list)
    quarters: list[tuple[int, int]] = field(default_factory=list)   # (année, trimestre)
    periodicity: str = "annual"                                     # annual | quarterly
    intent: str = "single"                                          # single | compare | trend | compare_trend
    qualitative: bool = False
    assumptions: list[str] = field(default_factory=list)
    clarification: str | None = None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("tickers", "metrics", "years", "quarters", "periodicity",
                                                "intent", "qualitative", "assumptions", "clarification")}


def _find_entities(raw: str) -> list[str]:
    norm = fold(raw)
    found: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    candidates = sorted(((alias, t) for t, (_, aliases) in ENTITIES.items() for alias in aliases),
                        key=lambda a: -len(a[0]))
    for alias, ticker in candidates:                       # alias longs d'abord : « morgan stanley » avant « morgan »
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", norm):
            if not any(s < m.end() and m.start() < e for s, e in taken):
                taken.append((m.start(), m.end()))
                found.append((m.start(), ticker))
    for m in re.finditer(r"(?<!\w)(JPM|BAC|WFC|GS|MS|C(?!['’]\w))(?!\w)", raw, re.IGNORECASE):
        found.append((m.start(), m.group(1).upper()))   # tickers sans sensibilité à la casse
    ordered: list[str] = []
    for _, ticker in sorted(found):
        if ticker not in ordered:
            ordered.append(ticker)
    return ordered


def _find_metrics(norm: str) -> list[str]:
    hits: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    aliases = sorted(((a, k) for k, m in METRICS.items() for a in m.aliases), key=lambda a: -len(a[0]))
    for alias, key in aliases:
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", norm):
            if not any(s < m.end() and m.start() < e for s, e in taken):
                taken.append((m.start(), m.end()))
                hits.append((m.start(), key))
    ordered: list[str] = []
    for _, key in sorted(hits):
        if key not in ordered:
            ordered.append(key)
    # A named ratio does not exhaust a broader, explicitly requested analytical dimension.
    profitability = re.search(r"\b(?:rentabilite|profitability|profitabilite)\b", norm)
    performance = re.search(r"performances? financieres?|financial performance", norm)
    if profitability or (performance and not ordered):
        ordered = list(dict.fromkeys([*ordered, *PROFITABILITY]))
    return ordered


def _find_years(norm: str) -> list[int]:
    years: list[int] = []
    ranges = re.findall(r"(20\d\d)\s*(?:-|–|—|a|to|au|through|jusqu'a|jusqu'en)\s*(20\d\d)", norm)
    ranges += re.findall(r"\b(?:entre|between)\s+(20\d\d)\s+(?:et|and)\s+(20\d\d)", norm)
    for a, b in ranges:
        lo, hi = sorted((int(a), int(b)))
        years += list(range(lo, hi + 1))
    years += [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", norm)]
    return sorted(set(years))


def _find_quarters(norm: str, years: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for q, y in re.findall(r"(?<![a-z0-9])[qt]([1-4])\s*(?:fy)?\s*(20\d\d)", norm):
        out.append((int(y), int(q)))
    for y, q in re.findall(r"(20\d\d)\s*[qt]([1-4])(?![0-9])", norm):
        out.append((int(y), int(q)))
    if len(years) == 1:
        # A list such as « Q2 et Q3 2025 » shares its only explicit year.
        out.extend((years[0], int(q)) for q in re.findall(r"\b[qt]([1-4])\b", norm))
        for start, end in re.findall(r"\b[qt]([1-4])\s*(?:-|a|au|to|through)\s*[qt]([1-4])\b", norm):
            first, last = sorted((int(start), int(end)))
            out.extend((years[0], q) for q in range(first, last + 1))
    words = {"premier": 1, "1er": 1, "first": 1, "1st": 1, "deuxieme": 2, "second": 2, "2nd": 2,
             "troisieme": 3, "third": 3, "3rd": 3, "quatrieme": 4, "fourth": 4, "4th": 4}
    for word, q in words.items():
        if re.search(rf"{word} (?:trimestre|quarter)", norm):
            for y in years:
                out.append((y, q))
    return sorted(set(out))


def plan_question(question: str, bank: str | None = None, year: int | None = None) -> Plan:
    plan = Plan(question=question.strip())
    raw, norm = question, normalize(question)
    tickers = _find_entities(raw)
    # « Morgan » seul désigne potentiellement JPMorgan ou Morgan Stanley.
    if re.search(r"\bmorgan\b", norm) and not re.search(r"\b(?:jp\s?morgan|j\.?p\.?\s?morgan|morgan\s+stanley)\b", norm):
        plan.clarification = "« Morgan » est ambigu : JPMorgan Chase (JPM) ou Morgan Stanley (MS) ?"
        return plan
    # Les superlatifs globaux demandent toutes les banques, pas la banque présélectionnée par l'UI.
    global_ranking = not tickers and bool(re.search(
        r"\b(?:qui|quelle?\s+banque|which\s+bank)\b.{0,90}\b(?:meilleur|meilleure|plus\s+rentable|best|highest|lowest|top|most\s+profitable)\b", norm))
    if any(w in norm for w in ALL_GROUP_WORDS) or global_ranking:
        tickers = list(ENTITIES)
    if not tickers and bank:
        tickers = [bank.upper()]
        plan.assumptions.append(f"Banque non précisée dans la question : {bank.upper()} (sélection de l'interface).")
    bad = [t for t in tickers if t not in ENTITIES]
    if bad:
        plan.clarification = f"Entité non couverte : {', '.join(bad)}. Périmètre : {', '.join(ENTITIES)}."
        return plan
    plan.tickers = tickers[:MAX_ENTITIES]

    years = _find_years(norm)
    bad_q = re.search(r"(?<![a-z0-9])[qt]([0-9])\s*(20\d\d)", norm)
    if bad_q and bad_q.group(1) not in "1234":
        plan.clarification = f"Trimestre invalide : T{bad_q.group(1)}. Utilisez T1 à T4 (ex. « T2 {bad_q.group(2)} »)."
        return plan
    quarters = _find_quarters(norm, years)
    if quarters or re.search(r"\b10-?q\b|trimestr|quarter", norm):
        plan.periodicity = "quarterly"
    if quarters:
        plan.quarters = quarters
        plan.years = sorted({y for y, _ in quarters})
    else:
        if year and not years:
            years = [year]
            plan.assumptions.append(f"Année non précisée dans la question : {year} (sélection de l'interface).")
        plan.years = years
    if plan.periodicity == "quarterly" and not plan.quarters:
        y = (plan.years or [2025])[-1]
        plan.clarification = (f"Quel trimestre ? Précisez par exemple « T2 {y} » (Q1 à Q3 publiés en 10-Q ; "
                              f"le T4 est calculé : exercice complet moins T1 à T3).")
        return plan
    bounds = (min(YEARS), max(YEARS) + (1 if plan.periodicity == "quarterly" else 0))
    outside = [y for y in plan.years if not bounds[0] <= y <= bounds[1]]
    if outside:
        plan.clarification = f"Période hors périmètre : {outside}. Exercices disponibles : {bounds[0]} à {bounds[1]}."
        return plan
    if not plan.years:
        plan.years = [max(YEARS)]
        plan.assumptions.append(f"Période non précisée : dernier exercice disponible (FY{max(YEARS)}).")
    if len(plan.years) > MAX_PERIODS:
        plan.years = plan.years[-MAX_PERIODS:]
        plan.assumptions.append(f"Période limitée aux {MAX_PERIODS} derniers exercices demandés.")

    metrics = _find_metrics(norm)
    if not metrics and re.search(r"rentab|profitab", norm):
        metrics = list(PROFITABILITY)
        plan.assumptions.append("Rentabilité : résultat net, ROE, ROA et coefficient d'exploitation.")
    if not metrics:
        metrics = list(OVERVIEW)
        plan.assumptions.append("Aucune métrique précisée : vue d'ensemble (revenus, résultat net, BPA, "
                                "coefficient d'exploitation, ROE, actifs).")
    if len(metrics) > MAX_METRICS:
        plan.assumptions.append(f"Limité aux {MAX_METRICS} premières métriques citées.")
    plan.metrics = metrics[:MAX_METRICS]

    if not plan.tickers:
        plan.clarification = ("Aucune banque reconnue dans la question. Périmètre : "
                              + ", ".join(f"{t} ({n})" for t, (n, _) in ENTITIES.items()) + ".")
        return plan

    periods = len(plan.quarters) if plan.periodicity == "quarterly" else len(plan.years)
    trend = periods > 1 or any(w in norm for w in TREND_WORDS)
    multi = len(plan.tickers) > 1
    plan.intent = ("compare_trend" if multi and trend else "compare" if multi else "trend" if trend else "single")
    if trend and periods == 1 and plan.periodicity == "annual":
        y = plan.years[0]
        plan.years = [yy for yy in range(max(min(YEARS), y - 2), y + 1)]
        plan.assumptions.append(f"Tendance demandée sans plage : {plan.years[0]}–{plan.years[-1]}.")
    plan.qualitative = any(w in norm for w in EXPLAIN_WORDS)
    return plan
