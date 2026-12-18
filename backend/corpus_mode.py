"""A frozen corpus is explicit and never refreshed from the network."""
import json
import os
from pathlib import Path
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent

def frozen():
    mode = os.getenv("DUOMIND_CORPUS_MODE", "frozen")
    if mode not in {"frozen", "live"}:
        raise ValueError("DUOMIND_CORPUS_MODE must be frozen or live")
    return mode == "frozen"

def require_live():
    if frozen():
        raise HTTPException(503, "Corpus figé — donnée absente ou hors périmètre. Aucun téléchargement SEC.")

def describe():
    if not frozen():
        return {"mode": "live"}
    dates = json.loads((ROOT/"data/snapshot_dates.json").read_text(encoding="utf8"))
    from filing_discovery import BANKS
    dates = {bank: dates[f"CIK{int(info['cik']):010d}"] for bank, info in BANKS.items()}
    return {"mode": "frozen", "last_companyfacts_filed": dates, "fiscal_years": [2020,2025]}
