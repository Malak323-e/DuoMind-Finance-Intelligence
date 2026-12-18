"""Optional, additive FastAPI router. Import manually in the existing main.py."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Literal
import sqlite3
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from assistant_synthesis import documentary_evidence, documentary_narrative

from .agents import Evidence
from .explore import Scope, prepare
from .grounded_pipeline import ResearchOrchestrator
from .indexer import BANKS, YEARS, corpus_status, status
from .quarterly_index import search
from .risk_topics import RISK_TERMS, risk_facets

router = APIRouter(prefix="/api/research", tags=["DuoMind AI Research SEC"])
ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "duomind_sec_research.sqlite3"


class ResearchRequest(BaseModel):
    question: str = Field(min_length=5, max_length=1200)
    bank: str | None = None
    year: int | None = None


class QuarterlyResearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1200)
    bank: str
    year: int
    quarter: int = Field(ge=1, le=3)
    document_type: str = "10-Q"
    risk_category: str | None = None
    section: str | None = None


class ExploreRequest(ResearchRequest):
    question: str = Field(min_length=3, max_length=1200)
    report: Literal["auto", "annual", "10-K", "EX-13", "10-Q"] = "auto"
    quarter: int | None = Field(default=None, ge=1, le=4)
    mode: Literal["documentary", "agentic"] = "documentary"


# Literal disclosure terminology. Mentioning these terms does not establish severity,
# effectiveness, a causal relationship, or that an exposure actually materialised.
RISK_ASPECTS = (
    ("exposure", "Exposition", "Exposure", (
        ("material risk exposures", "l’exposition aux risques significatifs"),
        ("trading inventory", "l’inventaire des positions de négociation"),
        ("interest rate", "les taux d’intérêt"), ("credit spreads", "les écarts de crédit"),
        ("foreign exchange", "les opérations de change"), ("counterparty", "la contrepartie"),
        ("collateral", "des garanties"), ("loan portfolio", "le portefeuille de prêts"))),
    ("consequence", "Conséquences potentielles", "Potential consequences", (
        ("credit losses", "des pertes de crédit"), ("trading losses", "des pertes de négociation"),
        ("financial losses", "des pertes financières"), ("reduced liquidity", "une réduction de la liquidité"),
        ("reputational damage", "l’atteinte à la réputation"), ("higher funding costs", "la hausse des coûts de financement"))),
    ("management", "Gestion décrite", "Disclosed management measures", (
        ("monitoring position limits", "la surveillance des limites de position"),
        ("quantitative risk models", "des modèles quantitatifs de risque"),
        ("daily reviews", "des revues quotidiennes"), ("stress testing", "des tests de résistance"),
        ("stress tests", "des tests de résistance"), ("risk appetite", "l’appétit pour le risque"),
        ("risk limits", "des limites de risque"), ("hedging", "la couverture"), ("diversification", "la diversification"))),
)


def _documentary_summary(result: dict, bank: str, year: int, question: str, quarter: int | None = None,
                         risk_category: str | None = None) -> dict:
    scope = {"bank": bank, "year": year, "quarter": quarter, "risk_category": risk_category}
    document = documentary_evidence(result, scope, "SEC", question)
    generated = result.get("status") == "generated_grounded_checks_passed" and document["level"] == "text_checked"
    mode = "ollama_selection" if generated else ("extractive_fallback" if result.get("status") == "extractive_fallback"
                                                 else "documentary")
    excerpts = document["excerpts"]
    narratives = {}
    for language, english in (("fr", False), ("en", True)):
        paragraphs = documentary_narrative(document, english)
        if excerpts and (risk_category or document.get("topics")):
            topics = {"credit": ("crédit", "credit"), "market": ("marché", "market"),
                "liquidity": ("liquidité", "liquidity"), "operational": ("opérations", "operations"),
                "cybersecurity": ("cybersécurité", "cybersecurity"), "regulatory": ("réglementation", "regulation"),
                "interest_rate": ("taux d’intérêt", "interest rates"), "capital": ("capital", "capital")}
            named = [label[english] for topic, label in topics.items()
                     if any(term in row["quote"].lower() for row in excerpts for term in RISK_TERMS[topic])]
            if named:
                heading = f"{bank} · {'Q' if english else 'T'}{quarter} {year}" if quarter else f"{bank} · {year}"
                paragraphs = [{"text": heading + (" — Risk topics in the extracts: " if english else
                    " — Thèmes de risque mentionnés dans les extraits : ") + ", ".join(named) + ".",
                    "references": list(dict.fromkeys(row["reference"] for row in excerpts))}]
                quoted = set()
                for facet, fr, en, phrases in RISK_ASPECTS:
                    matched = [(item, [original if english else local for original, local in phrases
                                       if original in item["quote"].casefold()]) for item in excerpts
                               if facet in risk_facets(item["quote"])]
                    if not matched:
                        continue
                    row, terms = max(matched, key=lambda entry: (len(entry[1]), entry[0]["quote"] not in quoted))
                    terms = list(dict.fromkeys(terms))[:3]
                    if not terms:
                        continue
                    joined = ((" and " if english else " et ").join(terms) if len(terms) < 3 else
                              ", ".join(terms[:-1]) + (" and " if english else " et ") + terms[-1])
                    subject = {"exposure": ("Le passage sur l’exposition traite de", "The exposure discussion mentions"),
                               "consequence": ("Parmi les conséquences évoquées, le dépôt mentionne", "In discussing potential consequences, the filing mentions"),
                               "management": ("Dans sa description de la gestion du risque, la banque mentionne", "In its discussion of risk management, the bank mentions")}[facet][english]
                    if not english and facet == "exposure":
                        subject = "Le passage sur l’exposition mentionne"
                    text = subject + " " + joined + "."
                    paragraph = {"text": text, "references": [row["reference"]]}
                    if row["quote"] not in quoted:
                        paragraph["quote"] = row["quote"]
                        quoted.add(row["quote"])
                    paragraphs.append(paragraph)
        narratives[language] = paragraphs
    return {"level": document["level"], "mode": mode, "excerpts": excerpts, "narrative": narratives}


@router.post("/quarterly/search")
def quarterly_search(payload: QuarterlyResearchRequest):
    bank = payload.bank.strip().upper()
    if bank not in BANKS or payload.year not in YEARS or payload.document_type != "10-Q":
        raise HTTPException(status_code=422, detail="Banque, année ou type de rapport non pris en charge.")
    if payload.section:
        raise HTTPException(status_code=422, detail="Le filtre par section n'est pas encore vérifié pour les 10-Q.")
    try:
        sources = search(DB, bank, payload.year, payload.quarter, payload.question, payload.risk_category)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = {"status": "documentary_retrieval" if sources else "no_results", "method": "10-Q FTS5; no LLM",
              "sources": sources, "warning": "Extraits SEC aux espacements normalisés, non certifiés ; sections non classifiées et pertinence à examiner."}
    if payload.risk_category:
        numbered = [{**row, "source_id": f"S{index}"} for index, row in enumerate(sources, start=1)]
        result["documentary_summary"] = _documentary_summary({**result, "sources": numbered}, bank, payload.year,
                                                             payload.question, payload.quarter, payload.risk_category)
    return result


def _respond(payload: ResearchRequest, multi_agent: bool, *, model_timeout: float = 150.0):
    bank = payload.bank.upper().strip() if payload.bank else None
    if bank and bank not in BANKS:
        raise HTTPException(status_code=422, detail="Banque non prise en charge")
    if payload.year is not None and payload.year not in YEARS:
        raise HTTPException(status_code=422, detail="Année autorisée : 2020–2025")
    try:
        return ResearchOrchestrator(DB, model_timeout=model_timeout).answer(
            payload.question, bank, payload.year, multi_agent, rank_passages=True)
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Index SEC indisponible.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Question ou périmètre de recherche invalide.") from exc


@router.get("/index/status")
def index_status():
    return status(DB)


@router.get("/corpus")
def corpus():
    try:
        return corpus_status(DB)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(status_code=503, detail="Index SEC indisponible.") from exc


@router.post("/explore")
def explore(payload: ExploreRequest):
    """Guided search for the Research workspace, using the existing verified pipeline."""
    query = prepare(payload.question, Scope(payload.bank.strip().upper() if payload.bank else None, payload.year,
                                           payload.report, payload.quarter, payload.mode))
    scope = query.scope
    metadata = {"scope": asdict(scope), "search_terms": list(query.phrases), "normalized_question": query.question,
                "topic": query.topic}
    if query.clarification:
        return {**metadata, "status": "clarification_needed", "reason": query.clarification, "sources": []}

    indexed = corpus()
    if not indexed["ready"]:
        return {**metadata, "status": "index_unavailable", "sources": []}
    quarterly = scope.report == "10-Q"
    filings = indexed["corpus"]["quarterly" if quarterly else "annual"]
    covered = any((not scope.bank or row["bank"] == scope.bank)
                  and (not scope.year or row["year"] == scope.year)
                  and (row["quarter"] == scope.quarter if quarterly else
                       scope.report == "annual" or row["doc_type"] == scope.report) for row in filings)
    if not covered:
        return {**metadata, "status": "scope_empty", "sources": []}

    pipeline = ResearchOrchestrator(DB)
    plan = pipeline.planner.plan(payload.question, scope.bank, scope.year, min_length=3)
    trace = [{"agent": "PlannerAgent", "status": "done"}]
    if quarterly:
        plan.update(quarter=scope.quarter, document_type="10-Q")
        rows = search(DB, scope.bank, scope.year, scope.quarter, query.question, phrases=query.phrases, restrict_risk=query.risk)
        sources = [Evidence(source_id=f"S{i}", **row) for i, row in enumerate(rows, 1)]
        agent = "QuarterlyRetrieval"
    else:
        if scope.report != "annual":
            plan["document_type"] = scope.report
        if not query.wants_value and pipeline.supports_selection(query.question, plan):
            plan["rank_complete_passages"] = True
        sources = pipeline.retriever.retrieve(DB, query.question, plan, phrases=query.phrases, restrict_risk=query.risk)
        agent = "RetrievalAgent"
    trace.append({"agent": agent, "status": "done", "retrieved": len(sources)})
    answer = pipeline.answer_from_evidence(query.question, plan, sources, trace, multi_agent=scope.mode == "agentic")
    if query.wants_value and answer["status"] != "documentary_table_fact_checked":
        answer["data_status"] = "not_identified"
    if scope.mode == "agentic" and answer.get("sources"):
        scopes = dict.fromkeys((row["bank"], row["year"]) for row in answer["sources"])
        answer["documentary_summaries"] = [_documentary_summary(answer, bank, year, query.question,
            scope.quarter, query.topic if query.risk else None) for bank, year in scopes]
    return {**metadata, **answer}


@router.post("/ask")
def rag_ask(payload: ResearchRequest):
    """Recherche documentaire sans appel LLM ni synthèse d'affirmations."""
    result = _respond(payload, multi_agent=False)
    if payload.bank and payload.year is not None:
        result["documentary_summary"] = _documentary_summary(result, payload.bank.upper().strip(),
                                                             payload.year, payload.question)
    return result


@router.post("/agents/ask")
def multiagent_ask(payload: ResearchRequest):
    """Recherche, modèle local et vérification avec nouvelle tentative contrôlée."""
    result = _respond(payload, multi_agent=True, model_timeout=18.0)
    if payload.bank and payload.year is not None:
        result["documentary_summary"] = _documentary_summary(result, payload.bank.upper().strip(), payload.year, payload.question)
    return result
