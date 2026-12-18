
import asyncio

from fastapi import APIRouter, HTTPException
from sec_client import get_bank_financials

router = APIRouter(
    prefix="/api/finance",
    tags=["Financial Comparison"]
)

METRICS = {
    "total_assets": "Total Assets",
    "total_liabilities": "Total Liabilities",
    "net_income": "Net Income",
}


@router.get("/compare")
async def compare_banks(year: int = 2025):
    # 1. Récupérer les données officielles
    jpm, bac = await asyncio.gather(
        get_bank_financials("JPM", year),
        get_bank_financials("BAC", year)
    )

    # 2. Extraire les informations financières
    jpm_financials = jpm["financials"]
    bac_financials = bac["financials"]

    comparison = []

    # 3. Comparer les mêmes indicateurs
    for metric, label in METRICS.items():
        jpm_fact = jpm_financials.get(metric)
        bac_fact = bac_financials.get(metric)

        if jpm_fact is None or bac_fact is None:
            raise HTTPException(
                status_code=422,
                detail=f"Données manquantes pour {metric}"
            )

        # Vérifier les unités et les périodes
        if jpm_fact["unit"] != bac_fact["unit"]:
            raise HTTPException(
                status_code=422,
                detail=f"Unités incompatibles : {metric}"
            )

        if (
            jpm_fact["period_start"] != bac_fact["period_start"]
            or jpm_fact["period_end"] != bac_fact["period_end"]
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Périodes incompatibles : {metric}"
            )

        jpm_value = jpm_fact["value"]
        bac_value = bac_fact["value"]

        # 4. Calcul déterministe en Python
        difference = jpm_value - bac_value

        difference_pct = (
            (difference / bac_value) * 100
            if bac_value != 0 else None
        )

        comparison.append({
            "metric": metric,
            "label": label,
            "unit": jpm_fact["unit"],
            "period_start": jpm_fact["period_start"],
            "period_end": jpm_fact["period_end"],
            "jpm": {
                "value": jpm_value,
                "billions": round(jpm_value / 1e9, 3),
                "source": jpm_fact["accession_number"]
            },
            "bac": {
                "value": bac_value,
                "billions": round(bac_value / 1e9, 3),
                "source": bac_fact["accession_number"]
            },
            "difference_billions": round(
                difference / 1e9, 3
            ),
            "difference_pct_vs_bac": (
                round(difference_pct, 2)
                if difference_pct is not None else None
            )
        })

    # 5. Retourner les résultats structurés
    return {
        "project": "DuoMind Finance Intelligence",
        "sector": "US Banking",
        "year": year,
        "banks": [
            {"ticker": "JPM", "name": jpm["bank"]},
            {"ticker": "BAC", "name": bac["bank"]}
        ],
        "comparison": comparison,
        "status": "success"
    }


# =====================================
# DUOMIND - DYNAMIC BANK COMPARISON
# =====================================

SUPPORTED_BANKS = {
    "JPM": "JPMorgan Chase",
    "BAC": "Bank of America",
    "WFC": "Wells Fargo",
    "C": "Citigroup",
    "GS": "Goldman Sachs",
    "MS": "Morgan Stanley",
}


@router.get("/compare-banks")
async def compare_selected_banks(
    bank_a: str = "JPM",
    bank_b: str = "BAC",
    year: int = 2025,
):
    bank_a = bank_a.strip().upper()
    bank_b = bank_b.strip().upper()

    if bank_a not in SUPPORTED_BANKS:
        raise HTTPException(
            status_code=400,
            detail=f"Banque non supportée : {bank_a}"
        )

    if bank_b not in SUPPORTED_BANKS:
        raise HTTPException(
            status_code=400,
            detail=f"Banque non supportée : {bank_b}"
        )

    if bank_a == bank_b:
        raise HTTPException(
            status_code=400,
            detail="Sélectionnez deux banques différentes."
        )


    if not 2020 <= year <= 2025:
        raise HTTPException(
            status_code=400,
            detail="Choisissez une année entre 2020 et 2025."
        )


    # Collecte parallèle des données financières SEC
    first, second = await asyncio.gather(
        get_bank_financials(bank_a, year),
        get_bank_financials(bank_b, year),
    )

    results = []

    for metric, label in METRICS.items():
        fact_a = first["financials"].get(metric)
        fact_b = second["financials"].get(metric)

        if not fact_a or not fact_b:
            results.append({
                "metric": metric,
                "label": label,
                "status": "unavailable",
                "reason": "Donnée manquante",
            })
            continue

        if (
            fact_a["unit"] != fact_b["unit"]
            or fact_a["period_start"] != fact_b["period_start"]
            or fact_a["period_end"] != fact_b["period_end"]
        ):
            results.append({
                "metric": metric,
                "label": label,
                "status": "unavailable",
                "reason": "Périodes ou unités incompatibles",
            })
            continue

        value_a = fact_a["value"]
        value_b = fact_b["value"]

        difference = value_a - value_b

        relative_difference = (
            100 * difference / value_b
            if value_b != 0
            else None
        )

        results.append({
            "metric": metric,
            "label": label,
            "status": "available",
            "unit": fact_a["unit"],
            "period_start": fact_a["period_start"],
            "period_end": fact_a["period_end"],
            "bank_a": {
                "ticker": bank_a,
                "value": value_a,
                "billions": round(value_a / 1e9, 3),
                "source": fact_a["accession_number"],
            },
            "bank_b": {
                "ticker": bank_b,
                "value": value_b,
                "billions": round(value_b / 1e9, 3),
                "source": fact_b["accession_number"],
            },
            "difference_billions": round(
                difference / 1e9, 3
            ),
            "difference_pct": (
                round(relative_difference, 2)
                if relative_difference is not None
                else None
            ),
        })

    return {
        "project": "DuoMind Finance Intelligence",
        "sector": "US Banking",
        "year": year,
        "bank_a": {
            "ticker": bank_a,
            "name": first["bank"],
        },
        "bank_b": {
            "ticker": bank_b,
            "name": second["bank"],
        },
        "comparison": results,
        "status": (
            "success"
            if all(
                row["status"] == "available"
                for row in results
            )
            else "partial"
        ),
    }

