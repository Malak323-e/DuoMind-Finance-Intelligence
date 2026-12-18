
import asyncio
import os
from datetime import date

from corpus_mode import frozen
import httpx
from fastapi import APIRouter, HTTPException

from companyfacts_cache import load_facts
from comparison import METRICS, SUPPORTED_BANKS
from sec_client import get_company

router = APIRouter(
    prefix="/api/finance",
    tags=["Historical Financial Analysis"],
)

async def load_company_facts(client, cik):
    try:
        return await load_facts(client, cik)
    except (OSError, ValueError) as exc:
        raise HTTPException(502, detail="Cache SEC XBRL illisible ou incohérent.") from exc


def extract_annual_fact(company_data, concept, year):
    observations = (
        company_data
        .get("facts", {})
        .get("us-gaap", {})
        .get(concept, {})
        .get("units", {})
        .get("USD", [])
    )

    valid = []

    for fact in observations:
        if fact.get("form") != "10-K":
            continue

        if fact.get("fp") != "FY":
            continue

        if fact.get("end", "")[:4] != str(year):
            continue

        if concept == "NetIncomeLoss":
            start = fact.get("start")
            end = fact.get("end")

            if not start or not end:
                continue

            try:
                duration = (
                    date.fromisoformat(end)
                    - date.fromisoformat(start)
                ).days
            except ValueError:
                continue

            if not 330 <= duration <= 380:
                continue

        elif "start" in fact:
            continue

        valid.append(fact)

    if not valid:
        return None

    # Dernière déclaration disponible pour la période.
    latest = max(
        valid,
        key=lambda fact: (
            fact.get("filed", ""),
            fact.get("accn", ""),
        ),
    )

    return {
        "value": latest["val"],
        "billions": round(latest["val"] / 1e9, 3),
        "period_start": latest.get("start"),
        "period_end": latest["end"],
        "filed": latest["filed"],
        "accession_number": latest["accn"],
        "concept": concept,
        "unit": "USD",
    }


@router.get("/history")
async def get_financial_history(
    bank_a: str = "JPM",
    bank_b: str = "BAC",
    metric: str = "net_income",
    start_year: int = 2020,
    end_year: int = 2025,
):
    bank_a = bank_a.strip().upper()
    bank_b = bank_b.strip().upper()

    if bank_a not in SUPPORTED_BANKS:
        raise HTTPException(
            status_code=400,
            detail=f"Banque non supportée : {bank_a}",
        )

    if bank_b not in SUPPORTED_BANKS:
        raise HTTPException(
            status_code=400,
            detail=f"Banque non supportée : {bank_b}",
        )

    if bank_a == bank_b:
        raise HTTPException(
            status_code=400,
            detail="Sélectionnez deux banques différentes.",
        )

    concept_mapping = {
        "total_assets": "Assets",
        "total_liabilities": "Liabilities",
        "net_income": "NetIncomeLoss",
    }

    if metric not in concept_mapping:
        raise HTTPException(
            status_code=400,
            detail="Indicateur financier non supporté.",
        )

    if not (2020 <= start_year <= end_year <= 2025):
        raise HTTPException(
            status_code=400,
            detail="Période autorisée : 2020 à 2025.",
        )

    user_agent = os.getenv("SEC_USER_AGENT", "")

    if not frozen() and (not user_agent or "example.com" in user_agent):
        raise HTTPException(
            status_code=503,
            detail="Configure SEC_USER_AGENT dans .env.",
        )

    # Identifier les deux banques
    company_a, company_b = await asyncio.gather(
        get_company(bank_a),
        get_company(bank_b),
    )

    # Deux téléchargements XBRL au maximum
    # au lieu d'un téléchargement par année.
    try:
        async with httpx.AsyncClient(
            timeout=60,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json",
            },
        ) as client:
            facts_a, facts_b = await asyncio.gather(
                load_company_facts(
                    client, company_a["cik"]
                ),
                load_company_facts(
                    client, company_b["cik"]
                ),
            )

    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Erreur de récupération SEC XBRL.",
        ) from exc

    concept = concept_mapping[metric]
    points = []

    for year in range(start_year, end_year + 1):
        fact_a = extract_annual_fact(
            facts_a, concept, year
        )

        fact_b = extract_annual_fact(
            facts_b, concept, year
        )

        comparable = (
            fact_a is not None
            and fact_b is not None
            and fact_a["period_end"] == fact_b["period_end"]
        )

        points.append({
            "year": year,
            "bank_a": fact_a,
            "bank_b": fact_b,
            "same_period_end": comparable,
        })

    complete = all(
        point["bank_a"] is not None
        and point["bank_b"] is not None
        and point["same_period_end"]
        for point in points
    )

    return {
        "project": "DuoMind Finance Intelligence",
        "metric": metric,
        "label": METRICS[metric],
        "unit": "USD",
        "start_year": start_year,
        "end_year": end_year,
        "bank_a": {
            "ticker": bank_a,
            "name": company_a["name"],
        },
        "bank_b": {
            "ticker": bank_b,
            "name": company_b["name"],
        },
        "points": points,
        "status": "success" if complete else "partial",
    }
