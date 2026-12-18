from fastapi import APIRouter
from fastapi.responses import Response

from .models import InsightsRequest, InsightsResult
from .orchestrator import InsightsOrchestrator
from .report_data import Output

router = APIRouter(prefix="/api/insights", tags=["AI Financial Insights"])
orchestrator = InsightsOrchestrator()


@router.post("/financial", response_model=InsightsResult)
async def financial_insights(scope: InsightsRequest) -> InsightsResult:
    return await orchestrator.run(scope)


@router.post("/exports/{output}", response_class=Response)
async def export_financial_report(output: Output, scope: InsightsRequest) -> Response:
    artifact = await orchestrator.export(scope, output)
    return Response(content=artifact.content, media_type=artifact.media_type, headers={
        "Content-Disposition": f'attachment; filename="{artifact.filename}"',
        "X-DuoMind-Report-Status": artifact.status,
        "X-DuoMind-Trace-Id": artifact.trace_id,
        "Cache-Control": "no-store",
    })
