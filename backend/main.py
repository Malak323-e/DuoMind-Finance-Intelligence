from public_access import PublicBoundary, origins, public

from comparison import router as comparison_router
from sec_client import router as sec_router
from duomind_research.router import router as research_router
from duomind_analyst.router import router as analyst_router
from duomind_assistant import router as assistant_router
from duomind_insights.router import router as insights_router
from corpus_mode import describe
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from quarterly import router as quarterly_router
from history import router as history_router
from advanced_analytics import router as advanced_router
from regulatory_metrics import router as regulatory_router
from nim_cet1_api import router as nim_cet1_router
from api_controle_coherence_trimestrielle import router as quality_router



from api_couverture_nim_cet1 import router as duomind_ratio_router

from duomind_analyst.router import AskRequest
from duomind_assistant import AssistantRequest
from duomind_research.router import ResearchRequest, QuarterlyResearchRequest, ExploreRequest
from duomind_insights.models import InsightsRequest
from corpus_mode import frozen

PUBLIC = public()
if PUBLIC and not frozen():
    raise ValueError("Public deployment requires a frozen verified corpus")

app = FastAPI(
    title="DuoMind Financial Intelligence API",
    description="Backend de la plateforme DuoMind",
    version="0.1.0",
    openapi_url=None if PUBLIC else "/openapi.json",
)
CORS_ORIGINS = origins()
PUBLIC_MODELS = {
    "assistant/ask": AssistantRequest, "analyst/ask": AskRequest,
    "research/ask": ResearchRequest, "research/agents/ask": ResearchRequest,
    "research/quarterly/search": QuarterlyResearchRequest, "research/explore": ExploreRequest,
    "insights/financial": InsightsRequest,
    **{"insights/exports/"+fmt: InsightsRequest for fmt in ("global-pdf","full-pdf","ai-pdf","csv","xlsx")},
}
if PUBLIC:
    app.add_middleware(PublicBoundary, models=PUBLIC_MODELS)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=['GET', 'POST'],
    expose_headers=["Content-Disposition", "X-DuoMind-Report-Status", "X-DuoMind-Trace-Id"],
    allow_headers=["Content-Type"]
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Keep FastAPI's error shape, without echoing submitted values or unknown field names.
    errors = [{"loc": item["loc"][:1] if item["type"] == "extra_forbidden" else item["loc"],
               "type": item["type"], "msg": item["msg"]} for item in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "corpus": describe(),
        "application": "DuoMind Finance Intelligence",
        "backend": "FastAPI",
        "version": "0.1.0"
    }

app.include_router(sec_router)
app.include_router(comparison_router)
app.include_router(history_router)
app.include_router(quarterly_router)
app.include_router(advanced_router)
app.include_router(regulatory_router)
app.include_router(nim_cet1_router)
app.include_router(quality_router)

app.include_router(duomind_ratio_router)
app.include_router(research_router)
app.include_router(analyst_router)
app.include_router(assistant_router)
app.include_router(insights_router)
