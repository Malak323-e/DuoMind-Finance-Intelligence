"""Routeur FastAPI additif : /api/analyst. À brancher dans main.py (voir install.py)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .catalog import ENTITIES
from .engine import AnalystEngine
from .sources import CompanyFactsLoader

router = APIRouter(prefix="/api/analyst", tags=["DuoMind Analyst (agents + XBRL)"])
ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / ".cache" / "duomind_xbrl"

_engine: AnalystEngine | None = None
_init_lock = threading.Lock()   # création unique du moteur
_run_lock = threading.Lock()    # exécutions sérialisées (parseur et caches non concurrents)


class AskRequest(BaseModel):
    question: str = Field(min_length=5, max_length=1200)
    bank: str | None = None
    year: int | None = Field(default=None, ge=2020, le=2026)
    include_research: bool | None = None


def _ciks() -> dict[str, int]:
    path = ROOT / "data" / "filings_all_2020_2025.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig")).get("filings", [])
        return {r["ticker"]: int(r["cik"]) for r in rows if r.get("ticker") and r.get("cik")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _research_hook(question: str, bank: str | None, year: int | None) -> dict:
    from duomind_research.grounded_pipeline import ResearchOrchestrator   # import tardif : facultatif
    db = ROOT / "data" / "duomind_sec_research.sqlite3"
    return ResearchOrchestrator(db).answer(question, bank, year, True)


def get_engine() -> AnalystEngine:
    global _engine
    with _init_lock:
        if _engine is None:
            _engine = AnalystEngine(ROOT, CACHE_DIR, CompanyFactsLoader(ROOT, _ciks()), _research_hook)
        return _engine


def set_engine(engine: AnalystEngine | None) -> None:
    """Injection (tests)."""
    global _engine
    _engine = engine


@router.post("/ask")
def ask(payload: AskRequest):
    bank = payload.bank.upper().strip() if payload.bank else None
    if bank and bank not in ENTITIES:
        raise HTTPException(status_code=422, detail=f"Banque non prise en charge : {bank}")
    engine = get_engine()
    with _run_lock:
        return engine.answer(payload.question, bank, payload.year, payload.include_research)


@router.get("/catalog")
def catalog():
    return get_engine().catalog()


@router.get("/status")
def status():
    engine = get_engine()
    with _run_lock:
        result = engine.status()
    cached = (ROOT / ".cache" / "sec_companyfacts").is_dir() and any(
        (ROOT / ".cache" / "sec_companyfacts").glob("CIK*.json"))
    configured = bool(os.getenv("SEC_USER_AGENT", "").strip()) and "example.com" not in os.getenv("SEC_USER_AGENT", "").lower()
    result["quarterly_source"] = bool(cached or configured)
    result["quarterly_source_note"] = ("Cache SEC local détecté" if cached else
        "SEC_USER_AGENT configuré (accès réseau non vérifié)" if configured else
        "10-Q non configurés : cache absent et SEC_USER_AGENT manquant")
    return result
