"""Validate editorial prose around immutable, source-backed claim tokens."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .analysis import READINGS, FinancialFact
from .models import Insight, NarrativeParagraph

Topic = Literal["overview", "trend", "comparison", "watch", "conclusion", "chart"]
TOKEN = re.compile(r"\[([FV][1-9][0-9]?|C_[a-z_]+)\]")
CLAUSE = r"\[V[1-9][0-9]?\]"
JOIN = (r"\s+et\s+|\s*,\s*tandis que\s+", r"\s+and\s+|\s*,\s*while\s+")
WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ’'-]+")
TRANSITIONS = (
    ("Sur ce périmètre", "Dans le détail", "Ce que montrent les chiffres",
     "En parallèle", "Dans le même temps", "S’agissant de", "Du côté de",
     "Sur le plan financier", "Pour situer ces résultats", "Dans cette lecture",
     "Sur la période étudiée", "À la lecture des données", "En complément",
     "Quant à la comparaison", "Pour la suite", "Avec ce recul",
     "Pour apprécier ces résultats", "En synthèse", "Au total",
     "Pour le bilan", "Pour la rentabilité", "Pour les revenus",
     "Pour l’efficience", "Pour les ratios publiés", "Pour les écarts entre banques",
     "Le point de vigilance", "La lecture d’ensemble", "Le repère principal"),
    ("Across the selected scope", "Looking more closely", "What the figures show",
     "Separately", "At the same time", "In the financial statements",
     "To put these results in context", "Over the period reviewed", "In the available data",
     "In addition", "Turning to the comparison", "Looking ahead",
     "To interpret these results", "Taken together", "Overall",
     "For the balance sheet", "For profitability", "For revenue",
     "For operating efficiency", "For published ratios", "For cross-bank differences",
     "The point to watch", "The overall picture", "The main reference point"),
)
NEUTRAL = (
    "a au aux avec ce ces cette chiffres chiffres clés comparaison constat côté d d’ dans de des "
    "du détail deuxième elle en ensemble et examen financier financière graphique indicateur "
    "indicateurs la le les leur leurs lecture même niveau on parallèle par période plan point "
    "pour premier principale principaux résultat résultats repère regard s s’ sélection données "
    "suivant sur synthèse temps un une vigilance vue à l’ autres cadre concerne fait faits "
    "notamment observations perspective qui repères section selon une d’ensemble tandis",
    "a across alongside and another as at available bank banks by chart data details evidence "
    "figures financial findings first for from further in indicator indicators level look looking "
    "main measure measures on one overall period point reference results scope second selected "
    "separately side the these this time to together turning values view while with "
    "according additionally facts other perspective observations section shown",
)
CONTEXT = {
    **READINGS,
    "balance_limits": (
        "La taille du bilan renseigne sur le volume comptable. L’appréciation de la rentabilité s’appuie sur le résultat et les ratios de rendement ; celle du risque, sur des mesures d’exposition et de capital.",
        "Balance-sheet size measures accounting scale. Profitability is assessed using earnings and returns, while risk assessment requires exposure and capital measures.",
    ),
    "regulatory_limits": (
        "La lecture des ratios publiés dépend de la définition et de l’approche déclarées par chaque banque. Les comparaisons ne sont retenues que lorsque ces méthodes sont compatibles.",
        "Published ratios depend on each bank’s stated definition and approach. Comparisons are retained only where those methods are compatible.",
    ),
    "restricted": (
        "Les écarts ne sont interprétables que sur les observations dont les contrôles de comparabilité autorisent le rapprochement.",
        "Differences can be interpreted only where the comparability checks allow the observations to be aligned.",
    ),
    "missing": (
        "La couverture est partielle. Les valeurs manquantes restent en dehors de l’interprétation.",
        "Coverage is partial. Missing values are excluded from the interpretation.",
    ),
    "filing_versions": (
        "Les versions des dépôts doivent être rapprochées avant de tirer une conclusion de cette variation.",
        "The filing versions should be reconciled before drawing a conclusion from this change.",
    ),
    "returns_vs_income": (
        "Le résultat net mesure le bénéfice en dollars. Les ratios de rendement permettent de lire ce résultat au regard des ressources mobilisées.",
        "Net income measures earnings in dollars. Return ratios put those earnings in the context of the resources used.",
    ),
    "efficiency_vs_earnings": (
        "Le coefficient d’exploitation éclaire le poids des charges dans les revenus ; le résultat net intègre aussi les autres postes du compte de résultat.",
        "The efficiency ratio puts expenses in the context of revenue, while net income also reflects the other income-statement items.",
    ),
}
TOPIC_ORDER = {"overview": 0, "comparison": 1, "trend": 2, "watch": 3, "conclusion": 4}


class ParagraphDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    prose: str = Field(min_length=4, max_length=470)


def contextual_tokens(facts: list[FinancialFact], quality: dict) -> set[str]:
    names = {name for fact in facts for name in fact.readings}
    metrics = {fact.metric for fact in facts}
    if "net_income" in metrics and metrics & {"roa", "roe"}:
        names.add("returns_vs_income")
    if {"net_income", "efficiency_ratio"} <= metrics:
        names.add("efficiency_vs_earnings")
    if any(fact.metric in {"total_assets", "total_liabilities"} for fact in facts):
        names.add("balance_limits")
    if any(fact.metric in {"nim", "cet1"} for fact in facts):
        names.add("regulatory_limits")
    if quality["comparisons_restricted"]:
        names.add("restricted")
    if quality["missing"]:
        names.add("missing")
    if any(fact.review_required for fact in facts):
        names.add("filing_versions")
    return names


def _check_frame(frame: str, english: bool) -> bool:
    allowed = set(NEUTRAL[english].split())
    allowed.update(word.casefold() for phrase in TRANSITIONS[english] for word in WORD.findall(phrase))
    frame = frame.replace("'", "’")
    words = WORD.findall(frame)
    return (len(words) <= 10 and all(word.casefold() in allowed for word in words)
            and re.fullmatch(r"[\s.,:!?—–()]*", WORD.sub("", frame)) is not None)


class AuthoredParagraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    frame: str = Field(max_length=100)
    fact_ids: list[str] = Field(min_length=1, max_length=3)
    syntax: Literal["separate", "joint", "contrast"]
    context: str | None

    def compose(self, facts: dict[str, FinancialFact], quality: dict, english: bool) -> ParagraphDraft:
        if not set(self.fact_ids) <= facts.keys() or len(self.fact_ids) != len(set(self.fact_ids)):
            raise ValueError("Each paragraph must reference distinct facts from the input.")
        selected = [facts[key] for key in self.fact_ids]
        allowed_context = contextual_tokens(selected, quality)
        frame = self.frame.strip(" ,.:")
        prepositions = ("across ", "at ", "for ", "in ", "on ", "over ", "to ", "turning ") if english else (
            "à ", "au ", "aux ", "dans ", "du ", "en ", "pour ", "sur ", "quant ", "s’agissant ")
        opening = f"{frame}, " if frame.casefold().startswith(prepositions) and _check_frame(frame, english) else ""
        claims = [f"[{key}]" for key in self.fact_ids]
        if self.syntax != "separate" and len(selected) >= 2:
            a, b = selected[:2]
            if not (a.review_required or b.review_required):
                opposite = (a.metric == b.metric and a.kind == b.kind and a.kind in {"trend", "qoq", "yoy"}
                            and a.first.period == b.first.period and a.second.period == b.second.period
                            and a.first.bank != b.first.bank and a.amount * b.amount < 0)
                if self.syntax == "contrast" and opposite:
                    join = ", while " if english else ", tandis que "
                else:
                    join = " and " if english else " et "
                claims[:2] = [join.join(f"[V{key[1:]}]" for key in self.fact_ids[:2]) + "."]
        context_key = self.context[2:] if self.context and self.context.startswith("C_") else ""
        if context_key == "profitability" and "returns_vs_income" in allowed_context:
            context_key = "returns_vs_income"
        context = f" [C_{context_key}]" if context_key in allowed_context else ""
        return ParagraphDraft(topic=self.topic, prose=opening + " ".join(claims) + context)


def render_narrative(drafts: list[ParagraphDraft], selected: dict[str, FinancialFact],
                     insights: dict[str, Insight], english: bool, quality: dict
                     ) -> tuple[list[NarrativeParagraph], dict[str, list[NarrativeParagraph]]]:
    paragraphs = []
    charts = {}
    used_context = set()
    comparison_topics = {"gap", "trend", "qoq", "yoy"}
    for draft in drafts:
        prose = draft.prose
        tokens = TOKEN.findall(prose)
        ids = list(dict.fromkeys("F" + token[1:] for token in tokens if token[0] in {"F", "V"}))
        frames = TOKEN.split(prose)[::2]
        if not ids or not set(ids) <= selected.keys() or len(set(tokens)) != len(tokens):
            raise ValueError("Each paragraph needs distinct selected evidence tokens, e.g. [F1] [F2].")
        if any(not _check_frame(frame, english) for frame in frames):
            raise ValueError("Outside tokens, use only the supplied editorial frame examples. Do not write labels or extra claims.")
        paired = set()
        contrasts = False
        for match in re.finditer(rf"({CLAUSE})({JOIN[english]})({CLAUSE})(?=\.)", prose, re.IGNORECASE):
            left, join, right = match.groups()
            paired.update((left[1:-1], right[1:-1]))
            a, b = (selected["F" + token[2:-1]] for token in (left, right))
            if join.strip().startswith(","):
                if not (a.metric == b.metric and a.kind == b.kind and a.kind in comparison_topics - {"gap"}
                        and a.first.period == b.first.period and a.second.period == b.second.period
                        and a.first.bank != b.first.bank and a.amount * b.amount < 0):
                    raise ValueError("A contrast requires opposite changes on the same metric and periods.")
                contrasts = True
        if any(token.startswith("V") and (token not in paired or selected["F" + token[1:]].review_required)
               for token in tokens):
            raise ValueError("Use [V1] et [V2]. (or 'and') for two compatible unqualified clauses, or use separate [F1] [F2] tokens.")
        facts = [selected[key] for key in ids]
        if any(not fact.sources for fact in facts):
            raise ValueError("Narrative claims must have official evidence.")
        allowed = contextual_tokens(facts, quality)
        context_ids = [token for token in tokens if token.startswith("C_")]
        if any(token[2:] not in allowed for token in context_ids):
            raise ValueError("Use context tokens only with a related financial fact.")
        topic = draft.topic
        if topic == "trend" and not any(f.kind in {"trend", "qoq", "yoy"} for f in facts):
            topic = "overview"
        if topic == "comparison" and not (contrasts or any(f.kind == "gap" for f in facts)):
            topic = "overview"
        if topic == "watch" and not {"balance_limits", "regulatory_limits", "restricted", "missing",
                                     "filing_versions"} & {t[2:] for t in context_ids}:
            topic = "overview"
        if topic == "chart" and len({f.metric for f in facts}) != 1:
            topic = "overview"
        # Each token is a complete statement. The model supplies paragraph structure and
        # short editorial connective text. Claim wording and citations are resolved locally.
        def joined(match: re.Match) -> str:
            left, link, right = match.groups()
            first, first_period = selected["F" + left[2:-1]].clause(english)
            second, second_period = selected["F" + right[2:-1]].clause(english)
            start = not prose[:match.start()].strip() or prose[:match.start()].rstrip().endswith(".")
            if first_period == second_period:
                when = first_period[0].upper() + first_period[1:] if start else first_period
                return f"{when}, {first}{link}{second}"
            first = first[0].upper() + first[1:] if start else first
            return f"{first} {first_period}{link}{second} {second_period}"

        prose = re.sub(rf"({CLAUSE})({JOIN[english]})({CLAUSE})(?=\.)", joined, prose, flags=re.IGNORECASE)
        for token in (key for key in tokens if not key.startswith("V")):
            if token in insights:
                statement = insights[token].text
                prefix = prose.split("[" + token + "]", 1)[0].rstrip()
                if prefix.endswith(",") and statement:
                    statement = statement[0].lower() + statement[1:]
            elif token in used_context and topic != "watch":
                statement = ""
            else:
                statement = CONTEXT[token[2:]][english]
                if topic != "chart":
                    used_context.add(token)
            prose = re.sub(rf"\[{token}\][.!?]?", lambda _: statement, prose, count=1)
        if topic == "conclusion" and set(ids) <= {key for prior in paragraphs for key in prior.fact_ids}:
            # A conclusion can interpret validated evidence without reciting its figures again.
            readings = [key[2:] for key in context_ids] or [name for fact in facts for name in fact.readings]
            used_text = " ".join(p.text for p in paragraphs)
            fresh = next((CONTEXT[k][english] for k in readings if CONTEXT[k][english] not in used_text), None)
            if not fresh:
                continue
            prose = fresh
        text = re.sub(r"\s+", " ", prose).strip()
        if topic == "chart":
            metric = facts[0].metric
            charts.setdefault(metric, []).append(NarrativeParagraph(topic="overview", text=text, fact_ids=ids))
        else:
            paragraphs.append(NarrativeParagraph(topic=topic, text=text, fact_ids=ids))
    if not any(p.topic == "overview" for p in paragraphs):
        raise ValueError("Write at least one overview paragraph.")
    if len({ref for p in paragraphs for ref in p.fact_ids}) > 1 and len(paragraphs) < 2:
        raise ValueError("Write at least two distinct executive paragraphs when several facts are selected.")
    distinct = {p.text: p for p in paragraphs}
    return sorted(distinct.values(), key=lambda p: TOPIC_ORDER[p.topic]), charts


def fallback_narrative(items: list[Insight], english: bool) -> list[NarrativeParagraph]:
    output = []
    for index in range(0, len(items), 2):
        pair = items[index:index + 2]
        prefix = ("In the available data, " if english else "Dans les données disponibles, ") if index == 0 else ""
        sentence = " ".join(item.text for item in pair)
        if prefix:
            sentence = prefix + sentence[:1].lower() + sentence[1:]
        output.append(NarrativeParagraph(topic="overview", text=sentence, fact_ids=[item.fact_id for item in pair]))
    return output
