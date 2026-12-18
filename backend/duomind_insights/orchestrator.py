from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from collections import OrderedDict
from dataclasses import replace
from math import ceil, isfinite
from time import perf_counter
from typing import Literal

import groq
from public_access import public
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .authoring import compose as write_financial_text
from .series_context import scope_context
from .coverage import ComparisonCoverage, dimensions
from .analysis import MAX_FACTS, MAX_INSIGHTS, FinancialAnalysisAgent, FinancialFact
from .collection import DataCollectionAgent, DataQualityAgent
from .models import InsightsRequest, InsightsResult, PreparedData
from .narrative import (CONTEXT, TRANSITIONS, AuthoredParagraph, ParagraphDraft,
                        contextual_tokens, fallback_narrative, render_narrative)

DEFAULT_MODEL = "openai/gpt-oss-20b"
PROMPT_VERSION = 53
CACHE_TTL = 1800
CACHE_SIZE = 128
COLLECTION_TIMEOUT = 60
MAX_INLINE_QUOTA_WAIT = 2
logger = logging.getLogger(__name__)


class SelectedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(pattern=r"^F[1-9][0-9]?$")
    emphasis: Literal["plain", "highlight", "context"]
    reading: str | None = Field(max_length=30)


class ModelDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observations: list[SelectedFact] = Field(min_length=1, max_length=58)
    paragraphs: list[ParagraphDraft] = Field(min_length=1, max_length=54)
    follow_up: Literal["check_methods", "check_accounting_versions"] | None


class ChartSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_id: str
    context: str | None


class AuthoredBriefing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraphs: list[AuthoredParagraph] = Field(min_length=1, max_length=12)
    charts: list[ChartSelection] = Field(max_length=42)


SYSTEM_PROMPT = """Write the DuoMind financial briefing in scope.language as JSON.
Write a short executive briefing and a separate charts object in the SAME response.
If multiple facts are available, write two to four executive paragraphs with distinct
evidence IDs: lead with an overview and close with a separate, evidence-based conclusion.
Lead with the most informative supported gap or change. Give each executive paragraph a
distinct fact. Do not repeat a figure to conclude: choose a fresh fact or a supported
context that explains how to interpret the figures. Prefer a concise briefing to filler.
For EACH metric in chart_metrics choose one representative fact_id for charts (prefer a
trend or a comparable gap). Use {"metric_name":"F1"} per eligible metric. For a single
available fact, one overview paragraph is sufficient. Charts may be empty only when chart_metrics is empty. Never infer a cause.
Charts are independent of the executive observation budget.
For each, write a short neutral introductory phrase in frame, or an empty string. Choose
and order up to three fact_ids. Syntax is separate for distinct sentences, joint to
combine the first two, or contrast for opposite changes on the same indicator and periods.
The backend supplies facts, figures, dates and citations. Keep the frame editorial like
frame_examples, without amounts, dates, bank names or conclusions. An optional context
token supplies the definition or caveat justified by the paragraph's evidence.
Start with overview. Omit unnecessary introductory phrases. Highlight key comparisons or trends, then close with an overall reading.
Use the charts object for indicator commentary. Cover required_metrics in the executive paragraphs. Distinguish earnings and returns from balance-sheet size.
Example output: {"paragraphs":[{"topic":"overview","frame":"Pour situer ces résultats",
"fact_ids":["F1","F2"],"syntax":"joint","context":null}],"charts":{}}.
Allowed topics are overview, trend, comparison, watch, conclusion, chart."""

FOLLOW_UP = {
    "check_methods": ("Les écarts relevés peuvent dépendre des méthodes de présentation. Vérifier les définitions dans les dépôts.",
                      "Presentation methods may affect the observations. Check the definitions in the filings."),
    "check_accounting_versions": ("Les versions comptables pourraient expliquer une partie des écarts. Vérifier les retraitements dans les dépôts.",
                                 "Accounting versions might account for part of the differences. Check the filings for restatements."),
}


class ProviderUnavailable(Exception):
    def __init__(self, reason: str, retry_after: int | None = None):
        self.reason = reason
        self.retry_after = retry_after


class InvalidDraft(Exception):
    pass


class MissingMetrics(InvalidDraft):
    def __init__(self, missing, selected_ids):
        self.selected_ids = selected_ids
        super().__init__("Missing required metrics: " + ", ".join(sorted(missing)))


class AIInsightsAgent:
    async def generate(self, *, key: str, model: str, context: dict, feedback: str | None = None) -> str:
        instructions = SYSTEM_PROMPT if context.get("chart_metrics") else (
            "Return JSON containing only paragraphs. In scope.language select evidence for the requested metrics. "
            "Use two to four paragraphs when multiple facts exist, one for a single fact. Start with overview. Use one or two fact_ids per paragraph (three maximum). "
            "When available, include both a change over time and a comparable cross-bank gap. "
            "Distribute required_metrics across paragraphs. Finish with a distinct supported conclusion. "
            "Choose frame from frame_examples or use an empty string. Use only supplied IDs. "
            "Python renders every financial claim, figure and citation. Do not infer causes."
        )
        messages = [{"role": "system", "content": instructions},
                    {"role": "user", "content": json.dumps({**context, "validation_feedback": feedback},
                                                            ensure_ascii=False, separators=(",", ":"))}]
        reasoning = {"reasoning_effort": "low"} if model in {DEFAULT_MODEL, "openai/gpt-oss-120b"} else {}
        response_format = {"type": "json_object"}
        required = context.get("required_metrics", []) if not context.get("chart_metrics") else []
        if reasoning and context.get("facts"):
            schema = AuthoredBriefing.model_json_schema()
            schema["properties"]["paragraphs"]["minItems"] = min(2, len(context["facts"]))
            properties = schema["$defs"]["AuthoredParagraph"]["properties"]
            properties["fact_ids"]["items"]["enum"] = [row[0] for row in context["facts"]]
            # Each documented metric has a bounded, independent choice among sourced facts.
            chart_options = {metric: {"type": "string", "enum": [row[0] for row in context["facts"] if row[1] == metric]}
                             for metric in context["chart_metrics"]}
            if chart_options:
                schema["properties"]["charts"] = {"type": "object", "properties": chart_options,
                    "required": list(chart_options), "additionalProperties": False}
            else:
                del schema["properties"]["charts"]
                schema["required"].remove("charts")
                # A scalar evidence slot prevents upstream rejection of long lists in narrative-only requests.
                paragraph = schema["$defs"]["AuthoredParagraph"]
                properties["fact_id"] = properties.pop("fact_ids")["items"]
                paragraph["required"].remove("fact_ids")
                paragraph["required"].append("fact_id")
                messages[0]["content"] = (
                    "Return only paragraphs. Select one fact_id per paragraph. Start with overview. "
                    "Choose a different fact for each required metric. Include a historical change and a "
                    "cross-bank gap when available. End with a distinct supported conclusion. Use syntax "
                    "separate, an empty frame and an appropriate supplied context or null. Python renders "
                    "the numbers and sources. Never infer causes."
                )
            if context["approved_context"]:
                properties["context"]["anyOf"][0]["enum"] = list(context["approved_context"])
            if required:
                # Constrain coverage at generation time. Every value still passes the existing verifier.
                choices = {metric: {"type": "string", "enum": [row[0] for row in context["facts"] if row[1] == metric]}
                           for metric in required}
                fields = {"lead": {"type": "string", "enum": required},
                          "selections": {"type": "object", "properties": choices,
                                         "additionalProperties": False, "required": required}}
                changes = [row[0] for row in context["facts"] if row[2] in {"trend", "qoq", "yoy"}]
                if changes:
                    fields["change"] = {"type": "string", "enum": changes}
                schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
                messages[0]["content"] = (
                    "Select exactly one supplied fact ID for each metric in selections. Prefer comparable gaps "
                    "for comparisons. Choose lead as the most informative metric. When requested, choose a "
                    "complementary historical fact for change. Python will render the facts in scope.language "
                    "and attach filing references. Never add numbers or causal claims."
                )
            slots = context.get("coverage_slots")
            if slots:
                fields = {slot: {"type": "string", "enum": options} for slot, options in slots.items()}
                fields["lead"] = {"type": "string", "enum": list(slots)}
                schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
                messages[0]["content"] = (
                    "Select one eligible financial fact per coverage slot. Choose the lead slot. "
                    "Use supported cross-bank differences and historical changes. Python renders the wording, "
                    "figures and references. Never infer causes."
                )
            response_format = {"type": "json_schema", "json_schema": {
                "name": "duomind_briefing", "strict": True, "schema": schema,
            }}
        try:
            async with asyncio.timeout(18), groq.AsyncGroq(
                api_key=key, base_url="https://api.groq.com",
                timeout=15.0, max_retries=0,
            ) as client:
                response = await client.chat.completions.create(
                    model=model, messages=messages, response_format=response_format,
                    temperature=0.25, max_completion_tokens=2600 if context.get("chart_metrics") else 1400, **reasoning,
                )
            if not response.choices or response.choices[0].finish_reason != "stop":
                raise InvalidDraft("Return a complete JSON response within the token limit.")
            raw = response.choices[0].message.content or ""
            expected = set(context.get("chart_metrics", []))
            if expected:
                try:
                    payload = json.loads(raw)
                    charts = payload.get("charts") if isinstance(payload, dict) else None
                    if not isinstance(charts, dict) or set(charts) != expected or not all(charts.values()):
                        raise InvalidDraft("Supply one sourced fact ID for each metric in chart_metrics.")
                except json.JSONDecodeError as exc:
                    raise InvalidDraft("Return complete JSON with paragraphs and charts.") from exc
            if reasoning and context.get("coverage_slots"):
                try:
                    picked = json.loads(raw)
                    slots = context["coverage_slots"]
                    lead = picked["lead"]
                    if set(picked) != set(slots) | {"lead"} or lead not in slots or any(
                            picked[k] not in options for k, options in slots.items()):
                        raise ValueError
                    ids = list(dict.fromkeys(picked[k] for k in [lead, *(k for k in slots if k != lead)]))
                    raw = json.dumps({"paragraphs": [
                        {"topic": "overview" if i == 0 else "comparison", "frame": "", "syntax": "separate",
                         "context": None, "fact_ids": [k]} for i, k in enumerate(ids)]})
                except (ValueError, KeyError, TypeError) as exc:
                    raise InvalidDraft("Use one eligible fact per coverage slot and choose an existing lead slot.") from exc
            elif reasoning and required:
                try:
                    chosen = json.loads(raw)
                    lead, picks = chosen["lead"], chosen["selections"]
                    if set(picks) != set(required) or lead not in required or set(chosen) != set(fields):
                        raise ValueError
                    ordered = [picks[m] for m in [lead, *(metric for metric in required if metric != lead)]]
                    if any(picks[m] not in choices[m]["enum"] for m in required):
                        raise ValueError
                    if changes:
                        if chosen["change"] not in changes:
                            raise ValueError
                        if chosen["change"] not in ordered:
                            ordered.append(chosen["change"])
                    raw = json.dumps({"paragraphs": [
                        {"topic": "overview" if i == 0 else "conclusion" if i == len(ordered) - 1 else "comparison",
                         "frame": "", "syntax": "separate", "context": None, "fact_ids": [key]}
                        for i, key in enumerate(ordered)]})
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidDraft("Choose one allowed observation per requested metric and a valid lead.") from exc
            elif reasoning and context.get("facts") and not expected:
                try:
                    payload = json.loads(raw)
                    for paragraph in payload["paragraphs"]:
                        if "fact_ids" in paragraph or not isinstance(paragraph["fact_id"], str):
                            raise ValueError
                        paragraph["fact_ids"] = [paragraph.pop("fact_id")]
                    raw = json.dumps(payload)
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidDraft("Select one supplied fact_id in each paragraph.") from exc
            return raw
        except (groq.APITimeoutError, TimeoutError) as exc:
            raise ProviderUnavailable("groq_timeout") from exc
        except groq.RateLimitError as exc:
            retry = exc.response.headers.get("retry-after", "").strip()
            try:
                value = float(retry)
                seconds = max(1, ceil(value)) if isfinite(value) and 0 <= value <= 86400 * 365 else None
            except ValueError:
                seconds = None
            raise ProviderUnavailable("groq_rate_limit", seconds) from exc
        except groq.APIConnectionError as exc:
            raise ProviderUnavailable("groq_network") from exc
        except groq.APIStatusError as exc:
            body = exc.body if isinstance(exc.body, dict) else {}
            error = body.get("error", body)
            code = error.get("code") if isinstance(error, dict) else None
            if code == "json_validate_failed":
                logger.info("Groq financial request HTTP %d category=json_validate_failed", exc.status_code)
                message = str(error.get("message", "")) if isinstance(error, dict) else ""
                if "fact_ids" in message and "maxItems" in message:
                    raise InvalidDraft("Use at most three fact_ids per paragraph. Split the metrics between paragraphs.") from exc
                raise InvalidDraft("Return a complete JSON object matching the supplied schema.") from exc
            if code in {"model_not_found", "model_decommissioned", "model_not_available"} or exc.status_code == 404:
                reason = "groq_model_unavailable"
            elif exc.status_code in {401, 403}:
                reason = "groq_authentication"
            elif exc.status_code == 413:
                reason = "groq_request_size"
            elif exc.status_code in {400, 422}:
                reason = "groq_request_invalid"
            else:
                reason = "groq_unavailable"
            logger.info("Groq financial request HTTP %d category=%s", exc.status_code, reason)
            raise ProviderUnavailable(reason) from exc
        except groq.GroqError as exc:
            raise ProviderUnavailable("groq_unavailable") from exc


class InsightValidator:
    def validate(self, raw: str, facts: dict[str, FinancialFact], follow_ups: list[str],
                 required_metrics: list[str], max_observations: int, quality: dict, english: bool) -> ModelDraft:
        if len(raw) > 12000:
            raise InvalidDraft("Return a short, scoped briefing.")
        executive_ids = None
        try:
            payload = json.loads(raw)
            if isinstance(payload, dict) and "observations" in payload:
                draft = ModelDraft.model_validate(payload)
            else:
                if isinstance(payload, dict) and isinstance(payload.get("charts"), dict):
                    charts = []
                    for metric, key in payload["charts"].items():
                        if key is None:
                            continue
                        if not isinstance(key, str) or key not in facts or facts[key].metric != metric:
                            raise InvalidDraft("Choose each chart ID from its own indicator.")
                        charts.append({"fact_id": key, "context": None})
                    payload = {**payload, "charts": charts}
                authored = AuthoredBriefing.model_validate({"charts": [], **payload} if isinstance(payload, dict) else payload)
                ids = list(dict.fromkeys(key for paragraph in authored.paragraphs for key in paragraph.fact_ids))
                if not set(ids) <= facts.keys():
                    raise InvalidDraft("Each paragraph must use evidence IDs from the current scope.")
                if len(ids) > max_observations:
                    anchors = [next((key for key in ids if facts[key].metric == metric), None)
                               for metric in required_metrics]
                    preferred = list(dict.fromkeys([*(key for key in anchors if key), *ids]))[:max_observations]
                    allowed = set(preferred)
                    ids = [key for key in ids if key in allowed]
                    authored.paragraphs = [p.model_copy(update={"fact_ids": [key for key in p.fact_ids if key in allowed]})
                                           for p in authored.paragraphs if allowed.intersection(p.fact_ids)]
                paragraphs = []
                used = set()
                for paragraph in authored.paragraphs:
                    paragraph.compose(facts, quality, english)  # Validate the original selection before editing.
                    fresh = [key for key in paragraph.fact_ids if key not in used]
                    if paragraph.topic != "chart" and fresh:
                        paragraph = paragraph.model_copy(update={"fact_ids": fresh})
                        used.update(fresh)
                    elif paragraph.topic not in {"conclusion", "chart"}:
                        continue
                    paragraphs.append(paragraph.compose(facts, quality, english))
                executive_ids = ids.copy()
                chart_metrics_seen = set()
                for item in authored.charts:
                    fact = facts.get(item.fact_id)
                    if fact is None or not fact.sources:
                        raise InvalidDraft("Chart selections must use sourced facts from this scope.")
                    if fact.metric in chart_metrics_seen:
                        continue
                    chart_metrics_seen.add(fact.metric)
                    paragraphs.append(AuthoredParagraph(topic="chart", frame="", fact_ids=[fact.id],
                                                        syntax="separate", context=item.context).compose(facts, quality, english))
                    if fact.id not in ids:
                        ids.append(fact.id)
                draft = ModelDraft(paragraphs=paragraphs, follow_up=None,
                                   observations=[SelectedFact(fact_id=key, emphasis="plain", reading=None) for key in ids])
        except (ValidationError, json.JSONDecodeError) as exc:
            raise InvalidDraft("Use the required paragraphs schema and valid evidence IDs.") from exc
        ids = [observation.fact_id for observation in draft.observations]
        if len(set(ids)) != len(ids) or set(ids) - facts.keys():
            raise InvalidDraft("Each fact_id must be provided in the current data and selected only once.")
        if len(executive_ids if executive_ids is not None else ids) > max_observations:
            raise InvalidDraft("Respect the max_observations in the input.")
        narrative_ids = executive_ids if executive_ids is not None else ids
        missing_metrics = set(required_metrics) - {facts[k].metric for k in narrative_ids}
        if missing_metrics:
            raise MissingMetrics(missing_metrics, narrative_ids)
        if any(item.reading is not None and item.reading not in facts[item.fact_id].readings for item in draft.observations):
            raise InvalidDraft("Choose a reading allowed for that exact fact, or use null.")
        if draft.follow_up is not None and draft.follow_up not in follow_ups:
            raise InvalidDraft("Select an authorized follow_up or use null.")
        return draft


class InsightsOrchestrator:
    def __init__(self, provider: AIInsightsAgent | None = None):
        self.collection = DataCollectionAgent()
        self.quality = DataQualityAgent()
        self.analysis = FinancialAnalysisAgent()
        self.provider = provider or AIInsightsAgent()
        self.validator = InsightValidator()
        self.cache: OrderedDict[str, tuple[float, float, InsightsResult]] = OrderedDict()
        self.locks = [asyncio.Lock() for _ in range(32)]
        self.provider_limit = asyncio.Semaphore(2)
        self.provider_backoff: dict[str, tuple[float, str]] = {}
        self.collections_in_flight: dict[str, asyncio.Task[PreparedData]] = {}

    async def prepare(self, scope: InsightsRequest) -> PreparedData:
        key = scope.model_dump_json(exclude={"regenerate", "language"})
        pending = self.collections_in_flight.get(key)
        if pending is None:
            pending = asyncio.create_task(self._prepare_data(scope))
            self.collections_in_flight[key] = pending

            def collected(task: asyncio.Task) -> None:
                self.collections_in_flight.pop(key, None)
                if not task.cancelled():
                    task.exception()

            pending.add_done_callback(collected)
        return await asyncio.shield(pending)

    async def _prepare_data(self, scope: InsightsRequest) -> PreparedData:
        trace = [{"agent": "Orchestrator", "status": "routed", "view": scope.view}]
        async with asyncio.timeout(COLLECTION_TIMEOUT):
            data = await self.collection.collect(scope)
        trace.extend([{"agent": "DataCollectionAgent", "status": "done", "records": len(data.records)}, *data.trace])
        quality = await self.quality.review(scope, data)
        limits = list(dict.fromkeys([*sorted(data.warnings), *(w for record in data.records for w in record.warnings)]))
        trace.append({"agent": "DataQualityAgent", "status": "partial" if quality["missing"] or limits or data.blocked
                      else "done", "missing": quality["missing"], "comparisons_restricted": data.blocked})
        return PreparedData(data, quality, limits, trace)

    async def export(self, scope: InsightsRequest, output):
        from .reporting import FinancialReportAgent
        return await FinancialReportAgent(self).run(scope, output)

    async def run(self, scope: InsightsRequest, *, prepared: PreparedData | None = None,
                  require_metrics: list[str] | None = None, use_model: bool = True) -> InsightsResult:
        started_at = perf_counter()
        model = os.getenv("GROQ_MODEL", "").strip() or DEFAULT_MODEL
        writer_mode = os.getenv("DUOMIND_FINANCIAL_WRITING", "auto").lower()
        use_model = use_model and writer_mode != "python"
        key = os.getenv("GROQ_API_KEY", "").strip() if use_model and writer_mode != "ollama" else ""
        try:
            prepared = prepared or await self.prepare(scope)
        except Exception as exc:
            logger.info("Financial insights data collection failed (%s)", type(exc).__name__)
            return InsightsResult(status="unavailable", origin="none", model=model, reason="data_unavailable",
                                  trace=[{"agent": "DataCollectionAgent", "status": "error", "error": type(exc).__name__}],
                                  validation={"status": "skipped", "attempts": 0})
        data, quality, limits, trace = prepared.collection, prepared.quality, prepared.limits, prepared.trace.copy()
        if require_metrics:
            selection = set(require_metrics)
            scoped_data = replace(data, records=[r for r in data.records if r.metric in selection],
                                  comparisons=[r for r in data.comparisons if r.first.metric in selection])
        else:
            scoped_data = data
        facts = self.analysis.prepare(scoped_data)
        coverage = None
        if require_metrics and scope.view == "analyst" and len(scope.banks) > 1:
            all_facts = self.analysis.prepare(scoped_data, limit=None)
            coverage = ComparisonCoverage(scoped_data, all_facts)
            # Reassign short IDs after prioritization so the existing ID validator stays unchanged.
            ordered = list(dict.fromkeys([*coverage.representatives, *coverage.facts]))[:MAX_FACTS]
            facts = {f"F{i}": replace(all_facts[k], id=f"F{i}") for i, k in enumerate(ordered, 1)}
        trace.append({"agent": "FinancialAnalysisAgent", "status": "done" if facts else "no_data", "facts": len(facts)})
        if not facts:
            trace.append({"agent": "AIInsightsAgent", "status": "skipped", "reason": "insufficient_data"})
            return InsightsResult(status="insufficient_data", origin="none", model=model, reason="insufficient_data",
                                  limits=limits, quality=quality, trace=trace, validation={"status": "skipped", "attempts": 0})
        english = scope.language == "en"
        eligible = {fact_id: fact for fact_id, fact in facts.items() if fact.sources}
        follow_ups = []
        if data.blocked and any(f.sources for f in facts.values()):
            follow_ups.append("check_methods")
        if any(item["review_required"] for item in data.reconciliation):
            follow_ups.append("check_accounting_versions")
        settings = scope.model_dump(exclude={"regenerate"})
        chart_metrics = list(dict.fromkeys(fact.metric for fact in eligible.values()))
        important = ("net_income", "total_assets", "total_liabilities", "roe", "roa", "efficiency_ratio")
        chart_metrics.sort(key=lambda metric: important.index(metric) if metric in important else len(important))
        priorities = ("net_income", "total_assets", "net_interest_income") if scope.is_quarterly else (
            "net_income", "roe", "efficiency_ratio")
        required = [metric for metric in priorities if metric in chart_metrics] if scope.view == "executive" else []
        if require_metrics:
            required = chart_metrics
        max_observations = min(16, max(9 if scope.view == "executive" else MAX_INSIGHTS, len(required),
                                       len(coverage.representatives) if coverage else 0))
        context = {"scope": settings,
                   "quality_counts": {"available": quality["available"], "missing": quality["missing"],
                                      "comparisons_restricted": data.blocked},
                   "allowed_follow_ups": follow_ups,
                   "required_metrics": required, "chart_metrics": chart_metrics if scope.view == "executive" else [],
                   "frame_examples": TRANSITIONS[english][:14],
                   "approved_context": {f"C_{name}": CONTEXT[name][english]
                                        for name in sorted(contextual_tokens(list(eligible.values()), quality))},
                   "max_observations": max_observations}
        context.update({
            "fact_fields": ["id", "metric", "relation", "amount", "unit", "bank_period_values", "review_required"],
            "facts": [[f.id, f.metric, f.kind, str(f.amount), f.unit,
                       [[r.bank, r.period, str(r.value)] for r in (f.first, f.second) if r is not None],
                       f.review_required] for f in eligible.values()],
            "coverage_by_metric": {metric: sum(r.metric == metric and r.value is not None for r in data.records)
                                   for metric in scope.metrics},
        })
        if coverage:
            retained = ComparisonCoverage(scoped_data, eligible)
            context["coverage_slots"] = retained.model_choices(eligible)
            context["coverage_required"] = sorted(coverage.required)
        writing_settings = [os.getenv("DUOMIND_FINANCIAL_WRITING", "auto"), os.getenv("DUOMIND_OLLAMA_WRITING", ""),
                            use_model, bool(key), "llama3.2:3b", 0.25, 2400]
        peers, series = scope_context(data, scope)
        signature = json.dumps(
            {"writer_settings": writing_settings, "context": context, "limits": limits, "quality": quality, "model": model, "version": PROMPT_VERSION,
             "records": [[r.bank, r.metric, r.period, str(r.value), r.unit, r.status, r.context,
                          [[s.bank,s.accession,s.url] for s in r.sources], r.warnings] for r in data.records],
             "source_records": [[record.model_dump() for record in fact.input_records()] for fact in facts.values()]},
            ensure_ascii=False, sort_keys=True,
        )
        alternate = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b").strip()
        cache_key = hashlib.sha256((signature + alternate).encode()).hexdigest()
        provider_scope = hashlib.sha256(f"{model}\0{key}".encode()).hexdigest()
        async with self.locks[int(cache_key[:2], 16) % len(self.locks)]:
            now = perf_counter()
            entry = None if public() else self.cache.get(cache_key)
            defaults = self.analysis.chart_defaults(data, english) if scope.view == "executive" else {}
            can_generate = use_model and (bool(key) or writing_settings[0] == "ollama" or writing_settings[1] == "1")
            if can_generate and entry and now < entry[1] and (not scope.regenerate or entry[0] > started_at):
                self.cache.move_to_end(cache_key)
                return entry[2].model_copy(update={"cached": True, "trace": [*entry[2].trace,
                                                  {"agent": "Orchestrator", "status": "cache_hit"}],
                                                  "chart_defaults": defaults})
            result = await self._interpret(key, model, alternate, provider_scope, context, facts, eligible, follow_ups,
                                           english, limits, quality, trace, coverage, use_model)
            if can_generate:
                async with self.provider_limit:
                    result = await write_financial_text(result, scope, key, defaults)
            result.peer_context, result.series_context = peers, series
            usable = entry and now < entry[1] and entry[2].status == "validated"
            if can_generate and usable and result.status == "unavailable" and not result.writing_provider:
                return entry[2].model_copy(update={"cached": True, "refresh_reason": result.reason, "chart_defaults": defaults,
                    "trace": [*result.trace, {"agent": "Orchestrator", "status": "cache_hit",
                                              "reason": result.reason}]})
            if not public() and (result.writing_provider or result.status == "validated" or (result.status == "not_validated" and not usable)):
                now = perf_counter()
                self.cache[cache_key] = (now, now + (CACHE_TTL if result.status == "validated" else 60), result)
                self.cache.move_to_end(cache_key)
                if len(self.cache) > CACHE_SIZE:
                    self.cache.popitem(last=False)
            return result.model_copy(update={"chart_defaults": defaults})

    async def _interpret(self, key, model, alternate, provider_scope, context, facts, eligible, follow_ups, english, limits, quality, trace, coverage=None, use_model=True):
        attempts = 0
        errors = []
        coverage_errors = []
        status = "unavailable"
        try:
            if not key:
                raise ProviderUnavailable("deterministic_requested" if not use_model else "ollama_requested"
                                          if os.getenv("DUOMIND_FINANCIAL_WRITING") == "ollama" else "groq_not_configured")
            if not eligible:
                raise ProviderUnavailable("no_verified_sources")
            feedback = None
            for attempts in (1, 2):
                retry_delay = None
                async with self.provider_limit:
                    route = provider_scope + "/" + model
                    until, reason = self.provider_backoff.get(route, (0, ""))
                    if perf_counter() < until:
                        if attempts == 1 and reason == "groq_model_unavailable" and alternate and alternate != model:
                            trace.append({"agent": "AIInsightsAgent", "status": "alternate_model", "reason": reason})
                            model = alternate
                            route = provider_scope + "/" + model
                            until, reason = self.provider_backoff.get(route, (0, ""))
                        if perf_counter() < until:
                            attempts -= 1
                            raise ProviderUnavailable(reason)
                    try:
                        raw = await self.provider.generate(key=key, model=model, context=context, feedback=feedback)
                    except ProviderUnavailable as exc:
                        delay = exc.retry_after or (1 if exc.reason in {"groq_timeout", "groq_network", "groq_unavailable"} else 60)
                        self.provider_backoff[route] = (max(until, perf_counter() + delay), exc.reason)
                        if attempts == 1 and exc.reason == "groq_model_unavailable" and alternate and alternate != model:
                            trace.append({"agent": "AIInsightsAgent", "status": "alternate_model", "reason": exc.reason,
                                          "attempt": attempts})
                            model = alternate
                            continue
                        if attempts != 1 or exc.reason not in {"groq_rate_limit", "groq_network", "groq_timeout", "groq_unavailable"} or delay > MAX_INLINE_QUOTA_WAIT:
                            raise
                        retry_delay = delay
                        wait_reason = exc.reason
                    except InvalidDraft as exc:
                        raw = None
                        feedback = str(exc)
                if retry_delay is not None:
                    trace.append({"agent": "AIInsightsAgent", "status": "quota_wait" if wait_reason == "groq_rate_limit" else "retry_wait", "attempt": attempts,
                                  "retry_after_seconds": retry_delay})
                    await asyncio.sleep(retry_delay)
                    continue
                trace.append({"agent": "AIInsightsAgent", "status": "generated" if raw is not None else "invalid_output",
                              "attempt": attempts})
                try:
                    if raw is None:
                        raise InvalidDraft(feedback)
                    draft = self.validator.validate(raw, eligible, follow_ups, context["required_metrics"],
                                                    context["max_observations"], quality, english)
                    used_readings = set()
                    selected = {}
                    evidence = {}
                    for index, item in enumerate(draft.observations):
                        fact = eligible[item.fact_id]
                        selected[item.fact_id] = fact
                        reading = item.reading if item.reading not in used_readings else None
                        evidence[item.fact_id] = fact.render(english, item.emphasis, reading, variant=index)
                        used_readings.add(item.reading)
                    prose_evidence = {key: fact.render(english, variant=index)
                                      for index, (key, fact) in enumerate(selected.items())}
                    paragraphs, charts = render_narrative(draft.paragraphs, selected, prose_evidence, english, quality)
                    verdict = None
                    if coverage:
                        keys = [k for paragraph in paragraphs for k in paragraph.fact_ids]
                        represented = set().union(*(dimensions(eligible[k]) for k in keys))
                        missing = sorted(coverage.required - represented)
                        verdict = {"complete": not missing, "missing": missing, "covered": sorted(represented),
                                   "required": sorted(coverage.required), "prior_rejections": coverage_errors.copy()}
                        if missing:
                            coverage_errors.append(missing)
                            raise InvalidDraft("Missing comparative coverage: " + ", ".join(missing))
                except (InvalidDraft, ValueError) as exc:
                    feedback = str(exc)
                    if coverage and isinstance(exc, MissingMetrics):
                        covered = set().union(*(dimensions(eligible[k]) for k in exc.selected_ids))
                        missing = sorted(coverage.required - covered)
                        coverage_errors.append(missing)
                        feedback += ". Missing comparative coverage: " + ", ".join(missing)
                    errors.append(feedback)
                    trace.append({"agent": "InsightValidator", "status": "rejected", "attempt": attempts,
                                  "reason": feedback})
                    if attempts == 1:
                        trace.append({"agent": "Orchestrator", "status": "repair_requested"})
                    continue
                trace.append({"agent": "InsightValidator", "status": "passed", "attempt": attempts})
                return InsightsResult(status="validated", origin="groq", model=model,
                    insights=list(evidence.values()), narrative=paragraphs, chart_narratives=charts, coverage=verdict,
                    hypotheses=[FOLLOW_UP[draft.follow_up][english]] if draft.follow_up else [],
                    limits=limits, quality=quality, trace=trace,
                    validation={"status": "passed", "attempts": attempts, "corrected": bool(errors), "errors": errors})
            status, reason = "not_validated", "coverage_failed" if coverage_errors and len(coverage_errors) == len(errors) else "validation_failed"
        except ProviderUnavailable as exc:
            reason = exc.reason
            trace.append({"agent": "AIInsightsAgent", "status": "skipped" if attempts == 0 else "error", "reason": reason})
            if attempts:
                logger.info("Groq financial insights unavailable (%s)", reason)
        trace.append({"agent": "Orchestrator", "status": "local" if not use_model else "fallback", "reason": reason})
        fallback = self.analysis.fallback(facts, english)
        verdict = None
        if coverage:
            fallback = [coverage.facts[k].render(english) for k in coverage.representatives]
            verdict = {**coverage.check(coverage.representatives), "prior_rejections": coverage_errors}
        return InsightsResult(coverage=verdict, status=status, origin="deterministic", model=model, reason=reason,
                              insights=fallback, narrative=fallback_narrative(fallback, english),
                              limits=limits, quality=quality, trace=trace,
                              validation={"status": "failed" if errors else "skipped", "attempts": attempts,
                                          "corrected": False, "errors": errors})
