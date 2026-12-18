"""Compose the Assistant briefing only from the Analyst output already verified for this turn."""
from time import perf_counter
import logging

from assistant_synthesis import documentary_narrative
from .analysis import READINGS
from .provenance import provenance, utc_now
from .models import InsightsRequest, PreparedData
from .router import orchestrator


async def compose_briefing(output: dict, analyst: dict, language: str, *, use_model: bool = True) -> None:
    start = perf_counter()
    synthesis = output["synthesis"]
    try:
        plan = analyst["plan"]
        periods = ([f"Q{q} {year}" for year, q in plan["quarters"]] if plan["periodicity"] == "quarterly"
                   else [f"FY{year}" for year in plan["years"]])
        scope = InsightsRequest(view="analyst", banks=plan["tickers"], metrics=plan["metrics"],
                                periods=periods, year=plan["years"][-1], language=language)
        data = orchestrator.collection.from_analyst(analyst, scope.is_quarterly)
        quality = await orchestrator.quality.review(scope, data)
        report = await orchestrator.run(scope, require_metrics=scope.metrics, use_model=use_model, prepared=PreparedData(data, quality, data.warnings, []))
        synthesis["briefing"] = {"origin": report.origin, "reason": report.reason, "model": report.model,
                                 "cached": report.cached, "validation": report.validation,
                                 "coverage": report.coverage, "trace": report.trace, "provenance": report.provenance}
        synthesis["financial_provenance"][language] = report.provenance
        references = {(block["metric"], cell["ticker"], cell["period"]): cell.get("evidence", [])
                      for block in analyst["results"] for cell in block["cells"]}
        paragraphs = []

        def add_paragraph(text, observations, writer=None):
            refs = []
            for fact in observations:
                for record in fact.records:
                    ids = references.get((fact.metric, record.bank, record.period))
                    if not ids:
                        raise ValueError("Missing Analyst reference")
                    refs.extend("A1-" + key for key in ids)
            if refs:
                paragraphs.append({"text": text, "references": list(dict.fromkeys(refs)), "writer": writer or "Python"})

        if report.coverage:
            facts = {item.fact_id: item for item in report.insights}
            keys = (list(dict.fromkeys(k for p in report.narrative for k in p.fact_ids))
                    if report.origin == "groq" else list(facts))
            by_metric = {}
            for k in keys:
                item = facts[k]
                by_metric.setdefault(item.metric, []).append(item)
            for metric, items in by_metric.items():
                text = " ".join(report.written_facts.get(item.fact_id, item.text) for item in items)
                reading = {"roa": "return_assets", "roe": "return_equity"}.get(metric)
                if reading and not any(item.fact_id in report.written_facts and ". " in report.written_facts[item.fact_id] for item in items):
                    text += " " + READINGS[reading][language == "en"]
                if metric == "efficiency_ratio" and not any(". " in report.written_facts.get(i.fact_id, "") for i in items) and any(item.kind == "gap" for item in items):
                    text += (" Under a comparable definition, a lower ratio means that operating costs absorb a smaller share of revenue."
                             if language == "en" else " À définition comparable, un coefficient plus bas indique une part plus faible des revenus absorbée par les charges.")
                writers = {report.writing_provider if item.fact_id in report.written_facts else "Python" for item in items}
                add_paragraph(text, items, " + ".join(sorted(writers)))
            if not report.coverage["complete"]:
                output["status"] = "partial"
        elif report.writing_provider or (report.origin == "groq" and report.status == "validated"):
            facts = {item.fact_id: item for item in report.insights}
            for paragraph in report.narrative:
                add_paragraph(paragraph.text, [facts[key] for key in paragraph.fact_ids], paragraph.writer)
        elif len(periods) > 1 and report.origin == "deterministic" and not quality["missing"]:
            # Reuse the same sourced gap and trend as the deterministic chart reading.
            # Keep the original summary if any requested metric lacks sourced observations.
            charts = orchestrator.analysis.chart_defaults(data, language == "en")
            if all(charts.get(metric) for metric in scope.metrics):
                for metric in scope.metrics:
                    items = charts[metric]
                    add_paragraph(" ".join(item.text for item in items), items)
        if len(scope.banks) > 1:
            for row in synthesis["financial"]:
                missing = [v["bank"] for v in row["values"] if v["status"] == "unavailable"]
                if missing:
                    label = row["metric"] if language == "en" else row["label"]
                    text = (f"No verified value for {label}" if language == "en" else f"Valeur non identifiée pour {label}")
                    paragraphs.append({"text": f"{text} · {row['period']} · {', '.join(missing)}.", "references": []})
        if paragraphs:
            synthesis["narrative"][language] = paragraphs + [
                p for doc in synthesis["documentary"] for p in documentary_narrative(doc, language == "en")]
    except Exception as exc:
        logging.getLogger(__name__).info("Assistant briefing fallback (%s)",type(exc).__name__)
        local = provenance("deterministic", "unavailable", "briefing_unavailable", generated_at=utc_now())
        synthesis["financial_provenance"][language] = local
        synthesis["briefing"] = {"origin": "deterministic", "reason": "briefing_unavailable", "provenance": local}
        output["status"] = "partial"
    output["briefing_elapsed_ms"] = round((perf_counter()-start)*1000)
    output["elapsed_ms"] += output["briefing_elapsed_ms"]
