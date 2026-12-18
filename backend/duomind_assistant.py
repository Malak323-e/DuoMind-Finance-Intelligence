"""Additive coordinator over existing deterministic Analyst and SEC Research services."""
from __future__ import annotations

import asyncio
import re
from time import perf_counter
from typing import Callable, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator
from public_access import public

from duomind_analyst.catalog import ENTITIES, METRICS, OVERVIEW, PROFITABILITY
from duomind_analyst.planner import _find_entities, _find_metrics, _find_years, _find_quarters, normalize
from duomind_analyst.router import AskRequest, ask as analyst_ask
from duomind_research.router import ResearchRequest, _respond
from duomind_research.risk_topics import RISK_TERMS, risk_category
from assistant_synthesis import summarize

router = APIRouter(prefix="/api/assistant", tags=["DuoMind Assistant"])


class ConversationContext(BaseModel):
    question: str = Field(min_length=5, max_length=1200)
    banks: list[str] = Field(default_factory=list, max_length=6)
    years: list[int] = Field(default_factory=list, max_length=6)
    metrics: list[str] = Field(default_factory=list, max_length=8)
    topics: list[str] = Field(default_factory=list, max_length=4)
    quarters: list[tuple[int, int]] = Field(default_factory=list, max_length=12)
    recent_banks: list[str] = Field(default_factory=list, max_length=6)
    intent: Literal["quantitative", "documentary", "mixed"] | None = None


    @model_validator(mode="after")
    def bounded_context(self):
        if public() and (any(b not in ENTITIES for b in self.banks+self.recent_banks)
                         or any(not 2020 <= year <= 2025 for year in self.years)
                         or any(not 2020 <= y <= 2025 or not 1 <= q <= 4 for y,q in self.quarters)
                         or any(not re.fullmatch(r"[\w -]{1,64}", m) for m in self.metrics+self.topics)):
            raise ValueError("Invalid context")
        return self


class AssistantRequest(BaseModel):
    question: str = Field(min_length=5, max_length=1200)
    bank: str | None = None
    year: int | None = Field(default=None, ge=1900, le=2100)
    research_mode: Literal["auto", "documentary", "agentic"] = "auto"
    context: ConversationContext | None = None
    language: Literal["fr", "en"] | None = None


class ToolArguments(BaseModel):
    question: str = Field(min_length=5, max_length=1200)
    bank: str | None = None
    year: int | None = None


COMPARE = re.compile(r"\b(?:compare|comparer|comparez|comparaison|comparison|versus|vs)\b")
PAIR = re.compile(r"\b(?:(?:les|ces) deux banques|both banks|(?:the|these) two banks)\b")
PRONOUN = re.compile(r"\b(?:leurs?|their|these banks)\b")
DOCUMENTARY = re.compile(r"risqu|\brisk|facteurs|\bdrivers\b|perspectives|outlook|strategie|strategy")
PERFORMANCE = re.compile(r"rentabil|profitab|performances? financ|financial performance|resultats financiers|financial results")


def _topic(text: str) -> str | None:
    category = risk_category(text)
    if category:
        return RISK_TERMS[category][0]
    if re.search(r"\bris(?:k|qu)", text):
        return "risk factors"
    if PERFORMANCE.search(text) or re.search(r"\b(?:facteurs|drivers)\b", text):
        return "financial performance"
    return None


def resolve_question(request: AssistantRequest) -> tuple[str, str | None]:
    """Resolve follow-ups from scoped fields. Legacy callers may supply just a question."""
    q = request.question.strip()
    norm = normalize(q)
    context = request.context
    explicit_banks = _find_entities(q)
    pair = PAIR.search(norm)
    pronoun = PRONOUN.search(norm) and not explicit_banks
    previous_quarter = re.fullmatch(r"(?:et (?:au |le )?trimestre precedent|(?:and )?(?:in |for )?the previous quarter)[ ?.!]*", norm)
    source = re.fullmatch(r"(?:quelle est la source de cette valeur|what is the source of this value)[ ?.!]*", norm)
    ratio = re.fullmatch(r"(?:explique|explain)\s+(?:ce|this)\s+(?:ratio|metric|indicateur)[ ?.!]*", norm)
    compare_with = re.match(r"^(?:compare|comparer|comparez)\s+(?:avec|with)\b", norm)
    years = _find_years(norm)
    period_comparison = bool(compare_with and years and not explicit_banks)
    bank_comparison = bool(compare_with and not period_comparison)
    continuation = re.match(r"^(?:et|and)\s+(?:(?:en|in|for)\s+20\d\d\b|(?:pour|for)\b|20\d\d\b)", norm)
    if re.fullmatch(r"(?:pourquoi cette evolution|why (?:this change|did it change))[ ?.!]*", norm):
        return q, "Précisez la banque, l’indicateur et l’exercice du rapport à consulter. Un écart numérique ne prouve pas sa cause."
    if not any((pair, pronoun, previous_quarter, source, ratio, compare_with, continuation)):
        return q, None
    active, recent, old_years, old_quarters, old_metrics, old_topic = [], [], [], [], [], None
    if context:
        legacy = normalize(context.question)
        active = list(dict.fromkeys(b for b in (context.banks or _find_entities(context.question)) if b in ENTITIES))
        recent = list(dict.fromkeys(b for b in (context.recent_banks or active) if b in ENTITIES))
        old_years = context.years or _find_years(legacy)
        old_quarters = context.quarters or _find_quarters(legacy, old_years)
        old_metrics = [m for m in (context.metrics if "metrics" in context.model_fields_set else _find_metrics(legacy)) if m in METRICS]
        old_topic = next((t for t in context.topics if t in {"risk factors", "financial performance", *(p for terms in RISK_TERMS.values() for p in terms)}), None)
        if old_topic is None and (context.intent in {"documentary", "mixed"} or DOCUMENTARY.search(legacy)):
            old_topic = _topic(legacy)
    banks = explicit_banks or active
    if pair:
        banks = explicit_banks or (active if len(active) >= 2 else recent)
        if len(banks) != 2:
            return q, "Précisez les deux banques à comparer."
    if bank_comparison:
        if len(active) != 1 or len(explicit_banks) != 1 or active == explicit_banks:
            return q, "Précisez deux banques différentes à comparer."
        banks = active + explicit_banks
    if not banks:
        return q, "Précisez la ou les banques de cette question de suivi."
    if not years and len(old_years) != 1:
        return q, "Précisez la période de cette question de suivi."
    if continuation and not explicit_banks and len(old_years) != 1 and not COMPARE.search(norm):
        return q, "Précisez la question et la période à modifier."
    quarters = _find_quarters(norm, years or old_years)
    if period_comparison:
        if len(old_years) != 1 or len(years) != 1 or len(old_quarters) > 1 or len(quarters) > 1:
            return q, "Précisez les deux périodes distinctes à comparer."
        if old_quarters:
            target = quarters or [(years[0], old_quarters[0][1])]
            if target == old_quarters:
                return q, "Précisez les deux périodes distinctes à comparer."
            quarters = old_quarters + target
        elif quarters:
            return q, "Précisez deux exercices ou deux trimestres pour une comparaison cohérente."
        elif years == old_years:
            return q, "Précisez les deux périodes distinctes à comparer."
        years = sorted(set(old_years + years))
    elif previous_quarter:
        if len(old_quarters) != 1:
            return q, "Précisez un seul trimestre de départ."
        y, quarter = old_quarters[0]
        quarters = [(y, quarter - 1) if quarter > 1 else (y - 1, 4)]
    elif not quarters and old_quarters and (not years or continuation and len(years) == 1):
        if len(old_quarters) != 1:
            return q, "Précisez un seul trimestre à reprendre."
        quarters = [(years[0], old_quarters[0][1])] if years else old_quarters
    if source and (len(banks) != 1 or len(old_metrics) != 1 or len(quarters) > 1):
        return q, "Pour identifier la source, précisez une banque, un indicateur et une seule période."
    if ratio and len(old_metrics) != 1:
        return q, "Précisez le ratio à expliquer."

    metrics = _find_metrics(norm)
    topic = _topic(norm) if DOCUMENTARY.search(norm) else None
    if not metrics and not topic:
        metrics = old_metrics
        topic = None if source or ratio else old_topic
    subjects = [METRICS[m].label.split(" (")[0] for m in metrics] + ([topic] if topic else [])
    if not subjects:
        return q, "Précisez l’indicateur ou le sujet à reprendre."
    period = " et ".join(f"Q{n} {y}" for y, n in quarters) if quarters else " et ".join(map(str, years or old_years))
    compare = bool(COMPARE.search(norm) or len(banks) > 1)
    action = "Compare " if compare else "Analyse "
    return f"{action}{' et '.join(subjects)} de {' et '.join(banks)} en {period}" + (" (source SEC)" if source else ""), None


def make_plan(request: AssistantRequest) -> dict:
    q, followup_error = resolve_question(request)
    if followup_error:
        return {"clarification": followup_error, "steps": []}
    if len(q) > 1200:
        return {"clarification": "Précisez la question de suivi en moins de 1200 caractères.", "steps": []}
    text = normalize(q)
    banks = _find_entities(q)
    years = _find_years(text)
    if re.search(r"\bmorgan\b", text) and not re.search(r"\b(?:jp\s?morgan|j\.?p\.?\s?morgan|morgan\s+stanley)\b", text):
        return {"clarification": "Précisez JPMorgan Chase ou Morgan Stanley.", "steps": []}
    selected = request.bank.upper().strip() if request.bank else None
    if selected and selected not in ENTITIES:
        return {"clarification": "La banque sélectionnée n'est pas couverte.", "steps": []}
    if banks and selected and selected not in banks:
        return {"clarification": "La banque sélectionnée ne correspond pas à la question. Précisez la banque souhaitée.", "steps": []}
    if not banks and selected:
        banks = [selected]
    if COMPARE.search(text) and len(banks) < 2 and len(years) < 2 and len(_find_quarters(text, years)) < 2:
        return {"clarification": "Pour comparer, précisez une deuxième banque ou indiquez deux périodes pour la même banque.", "steps": []}
    if not banks:
        return {"clarification": "Quelle banque souhaitez-vous étudier ?", "steps": []}
    if years and request.year is not None and request.year not in years:
        return {"clarification": "L'année sélectionnée ne correspond pas à la question. Précisez la période souhaitée.", "steps": []}
    if not years and request.year is not None:
        years = [request.year]
    if not years:
        return {"clarification": "Quel exercice souhaitez-vous étudier ?", "steps": []}
    if any(y < 2020 or y > 2025 for y in years):
        return {"clarification": "L'exercice demandé est hors du périmètre annuel 2020–2025.", "steps": []}
    if re.search(r"\b(?:meilleure? banque|best bank)\b", text) and not _find_metrics(text):
        return {"clarification": "Selon quel indicateur souhaitez-vous définir la meilleure banque ?", "steps": []}
    quantitative = bool(_find_metrics(text) or PERFORMANCE.search(text))
    causal = bool(re.search(r"\b(?:pourquoi|why|comment expliquer|what caused|quelles? causes?)\b", text))
    qualitative = causal or bool(DOCUMENTARY.search(text))
    overview = bool(re.fullmatch(r"(?:compare|comparer|comparez)\s+.+", text) and len(banks) >= 2
                    and re.fullmatch(r"(?:compare|comparer|comparez)\s+(?:jpm|bac|wfc|gs|ms|c)(?:\s+(?:et|and)\s+(?:jpm|bac|wfc|gs|ms|c))+\s+(?:(?:en|in)\s+)?20\d\d[?.! ]*", text))
    quantitative = quantitative or overview
    if not quantitative and not qualitative:
        return {"clarification": "Précisez l'indicateur financier ou le sujet documentaire à examiner.", "steps": []}
    if qualitative and (len(years) != 1 or len(banks) > 2):
        return {"clarification": "Pour la recherche documentaire, précisez un exercice et au plus deux banques.", "steps": []}
    if re.search(r"\b[qt](?:0|[5-9]|\d{2,})\b", text):
        return {"clarification": "Précisez un trimestre valide de Q1 à Q4.", "steps": []}
    quarter_periods = _find_quarters(text, years)
    quarterly_question = bool(quarter_periods or re.search(r"\b10-?q\b|trimestr|quarter|\b[qt][1-4]\b", text))
    if qualitative and quarterly_question and (len(quarter_periods) != 1 or quarter_periods[0][1] == 4):
        return {"clarification": "Pour la recherche 10-Q, précisez un trimestre Q1, Q2 ou Q3 et une année ; Q4 nécessite une recherche 10-K distincte.", "steps": []}
    if qualitative and quarterly_question and re.search(r"\b(?:section|rubrique)\b|\b(?:item|part(?:ie)?)\s+(?:\d|i{1,3}\b)", text):
        return {"clarification": "Le filtre par section du 10-Q n’est pas vérifié. Reformulez votre recherche sans contrainte de section si vous souhaitez des extraits du rapport complet.", "steps": []}
    steps = []
    topic = None
    if quantitative:
        steps.append({"tool": "analyst", "arguments": ToolArguments(question=q, bank=selected, year=request.year).model_dump()})
    if qualitative:
        mode = request.research_mode
        if mode == "auto":
            mode = "documentary" if re.search(r"extrait|passage|sans llm|documentary", text) else "agentic"
        # Translate only the requested risk category into SEC terminology; never choose a category implicitly.
        topic = _topic(text)
        research_question = q if causal else topic or q
        if topic == "financial performance" and "net_income" in _find_metrics(text) and not causal:
            research_question = "What factors affected net income and financial performance?"
        for bank in banks:
            if quarterly_question:
                steps.append({"tool": "research_quarterly", "selection_reason": "Période explicite : recherche limitée au dépôt 10-Q demandé.",
                              "arguments": {"question": research_question, "bank": bank,
                                            "year": quarter_periods[0][0], "quarter": quarter_periods[0][1],
                                            "requested_mode": mode,
                                            "risk_category": {"credit risk": "credit", "market risk": "market",
                                                              "liquidity risk": "liquidity"}.get(topic)}})
                continue
            steps.append({"tool": "research_" + mode,
                          "selection_reason": ("Automatique : demande de passages explicite."
                                               if request.research_mode == "auto" and mode == "documentary" else
                                               "Automatique : demande qualitative nécessitant une analyse."
                                               if request.research_mode == "auto" else
                                               "Mode demandé explicitement par l'utilisateur."),
                          "arguments": ToolArguments(question=research_question, bank=bank, year=years[0]).model_dump()})
    metrics = _find_metrics(text)
    if quantitative and not metrics:
        metrics = list(PROFITABILITY if re.search(r"rentabil|profitab", text) else OVERVIEW)
    return {"clarification": None, "method": "routage déterministe par règles", "banks": banks,
            "intent": "mixed" if qualitative and quantitative else "documentary" if qualitative else "quantitative",
            "quarters": quarter_periods, "overview": overview, "comparison": len(banks) > 1 and bool(COMPARE.search(text)),
            "resolved_question": q,
            "years": years, "metrics": metrics, "topics": [topic] if topic else [], "steps": steps}


# Both guarded model attempts must fit inside the Assistant’s 45-second tool deadline.
MODEL_ATTEMPT_TIMEOUT = 18.0


def _execute(tool: str, arguments: dict) -> dict:
    if tool == "analyst":
        return analyst_ask(AskRequest(**arguments, include_research=False))
    if tool == "research_quarterly":
        from duomind_research.router import QuarterlyResearchRequest, quarterly_search
        request = dict(arguments)
        mode = request.pop("requested_mode", "documentary")
        result = quarterly_search(QuarterlyResearchRequest(**request))
        sources = [{**source, "source_id": f"S{i}"} for i, source in enumerate(result["sources"], 1)]
        if any((s.get("bank"), s.get("year"), s.get("quarter"), s.get("doc_type")) !=
               (request["bank"], request["year"], request["quarter"], "10-Q") for s in sources):
            raise ValueError("Source trimestrielle hors du périmètre demandé.")
        fallback = mode == "agentic"
        if fallback and all(s.get("sha256") and s.get("chunk_id") is not None for s in sources):
            from duomind_research.agents import Evidence
            from duomind_research.router import DB, ResearchOrchestrator
            pipeline = ResearchOrchestrator(DB, model_timeout=MODEL_ATTEMPT_TIMEOUT)
            plan = pipeline.planner.plan(request["question"], request["bank"], request["year"])
            plan.update(quarter=request["quarter"], document_type="10-Q")
            trace = [{"agent": "PlannerAgent", "status": "done"},
                     {"agent": "QuarterlyRetrieval", "status": "done", "retrieved": len(sources)}]
            return pipeline.answer_from_evidence(request["question"], plan, [Evidence(**s) for s in sources], trace, True)
        return {"status": ("extractive_fallback" if fallback else "documentary_retrieval") if sources else "no_evidence",
                "execution_mode": "documentary", "sources": sources,
                "answer": "\n\n".join(f"[SEC:{s['source_id']}] {s['excerpt']}" for s in sources),
                "agent_trace": [{"agent": "QuarterlyRetrieval", "status": "done", "detail": f"{len(sources)} extraits 10-Q ; aucun appel LLM."}],
                "verification": {"passed": None, "partial": True},
                "issues": ["Recherche extractive 10-Q ; pertinence et sections à examiner."] +
                          (["Provenance trimestrielle incomplète : repli documentaire sans appel LLM."] if fallback else [])}
    if tool not in {"research_agentic", "research_documentary"}:
        raise ValueError("Outil non enregistré.")
    return _respond(ResearchRequest(**arguments), multi_agent=tool == "research_agentic",
                    model_timeout=MODEL_ATTEMPT_TIMEOUT)


async def run(request: AssistantRequest, execute: Callable = _execute, timeout: float = 45.0) -> dict:
    start = perf_counter()
    plan = make_plan(request)
    output = {"plan": plan, "results": [], "trace": [], "status": "clarification_needed",
              "limitations": ["Les contrôles automatiques ne constituent pas une certification financière ou sémantique."]}
    if plan["clarification"]:
        output["elapsed_ms"] = round((perf_counter() - start) * 1000)
        return output
    recent = (request.context.recent_banks or request.context.banks or _find_entities(request.context.question)) if request.context else []
    recent = plan["banks"] if len(plan["banks"]) > 1 else list(dict.fromkeys([*recent, *plan["banks"]]))
    output["conversation_context"] = {"question": plan["resolved_question"], "banks": plan["banks"],
                                      "years": plan["years"], "metrics": plan["metrics"], "topics": plan["topics"],
                                      "quarters": plan["quarters"], "intent": plan["intent"],
                                      "recent_banks": [b for b in recent if b in ENTITIES]}
    for step in plan["steps"]:
        began = perf_counter()
        try:
            result = await asyncio.wait_for(asyncio.to_thread(execute, step["tool"], step["arguments"]), timeout)
            output["results"].append({"tool": step["tool"], "arguments": step["arguments"], "data": result})
            output["trace"].append({"tool": step["tool"], "status": "completed", "elapsed_ms": round((perf_counter() - began) * 1000)})
        except asyncio.TimeoutError:
            output["trace"].append({"tool": step["tool"], "status": "timeout", "elapsed_ms": round((perf_counter() - began) * 1000)})
            output["limitations"].append("Délai dépassé : le travail sous-jacent peut se terminer en arrière-plan.")
        except Exception:
            output["trace"].append({"tool": step["tool"], "status": "error", "elapsed_ms": round((perf_counter() - began) * 1000)})
            output["limitations"].append("Un outil est indisponible ; les autres résultats sont conservés.")
    good = [r for r in output["results"] if r["data"].get("status") not in ("no_data", "no_evidence", "clarification_needed")]
    partial = (len(output["results"]) != len(plan["steps"]) or len(good) != len(output["results"]) or
               any(r["data"].get("status") in ("partial", "extractive_fallback") or
                   r["data"].get("verification", {}).get("passed") is False or
                   r["data"].get("verification", {}).get("partial") is True
                   for r in output["results"]))
    output["status"] = "partial" if partial else "completed"
    output["synthesis"] = summarize(plan, output["results"])
    output["elapsed_ms"] = round((perf_counter() - start) * 1000)
    if output["synthesis"]["coverage"]["unavailable_cells"]:
        output["status"] = "partial"
    return output


@router.post("/ask")
async def ask(request: AssistantRequest):
    output = await run(request)
    analyst = next((item["data"] for item in output["results"] if item["tool"] == "analyst"), None)
    if analyst and (request.research_mode != "documentary" or len(output["plan"]["banks"]) > 1) and analyst.get("verification", {}).get("passed") is True:
        plan = output["plan"]
        if len(plan["metrics"]) > 1 or len(plan["years"]) > 1 or len(plan["banks"]) > 1 or plan["intent"] == "mixed":
            from duomind_insights.assistant import compose_briefing
            await compose_briefing(output, analyst, request.language or (
                "en" if re.search(r"\b(?:what|how|between|income of|and|profitability|compare the)\b", request.question, re.I) else "fr"), use_model=request.research_mode != "documentary")
    return output
