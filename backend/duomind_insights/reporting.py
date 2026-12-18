from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from duomind_analyst.catalog import METRICS

from .models import InsightsRequest, InsightsResult, ReportGenerationAgent
from .report_data import MIME, Output, ReportArtifact, ReportData, ReportSection, period_key
from .spreadsheet import export_csv, export_excel

if TYPE_CHECKING:
    from .orchestrator import InsightsOrchestrator

logger = logging.getLogger(__name__)
HISTORY = ("Repère historique", "Historical context")


class FinancialReportAgent(ReportGenerationAgent):
    def __init__(self, orchestrator: InsightsOrchestrator):
        self.orchestrator = orchestrator

    async def run(self, scope: InsightsRequest, output: Output) -> ReportArtifact:
        scope = scope.model_copy(update={"regenerate": False})
        if output == "global-pdf":
            scope = scope.executive_scope()
        trace_id = uuid4().hex
        logger.info("ReportGenerationAgent %s started format=%s view=%s", trace_id, output, scope.view)
        try:
            primary = await self.orchestrator.prepare(scope)
        except Exception as exc:
            logger.warning("ReportGenerationAgent %s collection_failed type=%s", trace_id, type(exc).__name__)
            raise HTTPException(503, {"code": "report_data_unavailable", "trace_id": trace_id}) from exc
        data = ReportData(scope, primary, datetime.now(ZoneInfo("Africa/Casablanca")), trace_id,
                          global_scope=output == "global-pdf",
                          traces=[*primary.trace, {"agent": "ReportGenerationAgent", "status": "planned",
                                                   "format": output, "records": len(primary.collection.records)}])
        result = None
        if output.endswith("-pdf"):
            result = await self._report_insights(data)
            if output in {"full-pdf", "global-pdf"}:
                await self._add_context(data)
        status = result.status if result else "data_only"
        if result and result.origin in {"groq", "ollama"} and data.documented_metrics - data.groq_coverage(result):
            status = "partially_validated"
        data.traces.append({"agent": "ReportGenerationAgent", "status": "generated", "format": output})
        try:
            content = await asyncio.to_thread(self.generate, scope, result, data=data, output=output)
        except Exception as exc:
            logger.error("ReportGenerationAgent %s render_failed type=%s", trace_id, type(exc).__name__)
            raise HTTPException(500, {"code": "report_generation_failed", "trace_id": trace_id}) from exc
        logger.info("ReportGenerationAgent %s generated status=%s bytes=%d", trace_id, status, len(content))
        return ReportArtifact(content, data.filename(output), MIME[output], trace_id, status)

    async def _report_insights(self, data: ReportData) -> InsightsResult:
        result = await self.orchestrator.run(data.scope, prepared=data.primary)
        data.traces.extend(result.trace[len(data.primary.trace):])
        return result

    def _historical_scope(self, data: ReportData) -> InsightsRequest | None:
        scope = data.scope
        year, quarter = period_key(data.periods[-1])
        selected = [metric for metric in scope.metrics if metric in METRICS]
        selection = [metric for metric in selected if METRICS[metric].unit == "USD"] or selected
        historical_metric = "net_income" if "net_income" in selection else next(iter(selection), None)
        common = {"banks": scope.banks, "year": year, "language": scope.language}
        if len(data.periods) == 1 and historical_metric and year > 2020 and (not quarter or METRICS[historical_metric].unit == "USD"):
            if quarter:
                periods = [f"Q{quarter} {y}" for y in range(max(2020, year - 3), year + 1)]
                return InsightsRequest(view="analyst", periods=periods, metrics=[historical_metric], **common)
            else:
                view = "annual_history" if len(scope.banks) == 2 and historical_metric in {
                    "net_income", "total_assets", "total_liabilities",
                } and scope.view == "snapshot" else "analyst"
                return InsightsRequest(view=view, start_year=max(2020, year - 4), end_year=year,
                                       metrics=[historical_metric], **common)
        return None

    async def _add_context(self, data: ReportData) -> None:
        scope = self._historical_scope(data)
        if scope is not None:
            try:
                collected = await self.orchestrator.prepare(scope)
            except Exception:
                data.traces.append({"agent": "ReportGenerationAgent", "status": "context_unavailable", "view": scope.view})
                data.warnings.append(f"{HISTORY[data.english]} · {'unavailable' if data.english else 'indisponible'}")
            else:
                data.supplements.append(ReportSection(HISTORY, collected))

    def generate(self, scope: InsightsRequest, result: InsightsResult | None, *,
                 data: ReportData, output: Output) -> bytes:
        if output == "xlsx":
            return export_excel(data)
        if output == "csv":
            return export_csv(data)
        from .pdf_report import export_pdf
        if result is None:
            raise ValueError("PDF generation requires an insights status.")
        return export_pdf(data, result, ai_only=output == "ai-pdf")
