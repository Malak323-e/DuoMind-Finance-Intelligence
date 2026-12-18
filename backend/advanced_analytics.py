
import asyncio
import os
from datetime import date

from corpus_mode import frozen
import httpx
from fastapi import APIRouter, HTTPException

from comparison import SUPPORTED_BANKS
from history import load_company_facts
from sec_client import get_company


router = APIRouter(
    prefix="/api/finance",
    tags=["Advanced Banking Analytics"],
)

CONCEPTS = {
    "net_income": "NetIncomeLoss",
    "assets": "Assets",
    "equity": "StockholdersEquity",
    "net_interest_income": "InterestIncomeExpenseNet",
}


# =====================================
# 1. EXTRACTION DES VALEURS ANNUELLES
# =====================================

def find_annual_fact(
    company_facts: dict,
    concept: str,
    year: int,
    *,
    instant: bool,
):
    observations = (
        company_facts.get("facts", {})
        .get("us-gaap", {})
        .get(concept, {})
        .get("units", {})
        .get("USD", [])
    )

    end = date(year, 12, 31).isoformat()
    start = date(year, 1, 1).isoformat()

    candidates = []

    for fact in observations:
        if (
            fact.get("form") != "10-K"
            or fact.get("end") != end
        ):
            continue

        if instant:
            if "start" in fact:
                continue
        elif fact.get("start") != start:
            continue

        if type(fact.get("val")) not in (int, float):
            continue

        candidates.append(fact)

    if not candidates:
        return None

    # Derniere observation publiee pour la periode.
    # Elle peut inclure un retraitement comptable.
    chosen = max(
        candidates,
        key=lambda item: (
            item.get("filed", ""),
            item.get("accn", ""),
        ),
    )

    return {
        "value": chosen["val"],
        "concept": concept,
        "unit": "USD",
        "form": chosen["form"],
        "filed": chosen.get("filed"),
        "accession_number": chosen["accn"],
        "period_start": chosen.get("start"),
        "period_end": chosen["end"],
    }


# =====================================
# 2. CALCUL DES INDICATEURS BANCAIRES
# =====================================

def compute_metrics(
    company_facts: dict,
    year: int,
):
    income = find_annual_fact(
        company_facts,
        CONCEPTS["net_income"],
        year,
        instant=False,
    )

    assets_start = find_annual_fact(
        company_facts,
        CONCEPTS["assets"],
        year - 1,
        instant=True,
    )

    assets_end = find_annual_fact(
        company_facts,
        CONCEPTS["assets"],
        year,
        instant=True,
    )

    equity_start = find_annual_fact(
        company_facts,
        CONCEPTS["equity"],
        year - 1,
        instant=True,
    )

    equity_end = find_annual_fact(
        company_facts,
        CONCEPTS["equity"],
        year,
        instant=True,
    )

    nii = find_annual_fact(
        company_facts,
        CONCEPTS["net_interest_income"],
        year,
        instant=False,
    )

    # ROA / ROE :
    # Resultat net divise par la moyenne
    # de deux soldes annuels successifs.

    def return_ratio(
        opening,
        closing,
        denominator_name,
    ):
        if not (income and opening and closing):
            return None

        average = (
            opening["value"] + closing["value"]
        ) / 2

        if average <= 0:
            return None

        return {
            "value_pct": round(
                100 * income["value"] / average,
                3,
            ),
            "method": (
                "Net income / mean(opening and "
                f"closing {denominator_name}) × 100"
            ),
            "method_note": (
                "Two-point average approximation; "
                "may differ from the bank's "
                "published ratio."
            ),
            "numerator": income,
            "opening_balance": opening,
            "closing_balance": closing,
            "average_denominator_usd": average,
        }

    return {
        "roa": return_ratio(
            assets_start,
            assets_end,
            "assets",
        ),
        "roe": return_ratio(
            equity_start,
            equity_end,
            "shareholders' equity",
        ),
        "nii": (
            {
                "value_usd": nii["value"],
                "billions_usd": round(
                    nii["value"] / 1e9,
                    3,
                ),
                "method": (
                    "Reported US-GAAP net interest "
                    "income (not estimated)"
                ),
                "source": nii,
            }
            if nii
            else None
        ),
    }


# =====================================
# 3. API ADVANCED BANKING ANALYTICS
# =====================================

@router.get("/advanced")
async def compare_advanced_banking(
    bank_a: str = "JPM",
    bank_b: str = "BAC",
    year: int = 2025,
):
    bank_a = bank_a.strip().upper()
    bank_b = bank_b.strip().upper()

    if (
        bank_a not in SUPPORTED_BANKS
        or bank_b not in SUPPORTED_BANKS
    ):
        raise HTTPException(
            status_code=400,
            detail="Unsupported bank ticker.",
        )

    if bank_a == bank_b:
        raise HTTPException(
            status_code=400,
            detail="Choose two different banks.",
        )

    if not 2020 <= year <= 2025:
        raise HTTPException(
            status_code=400,
            detail="Choose a year from 2020 to 2025.",
        )

    user_agent = os.getenv(
        "SEC_USER_AGENT", ""
    )

    if not frozen() and (
        not user_agent
        or "example.com" in user_agent
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Set SEC_USER_AGENT in backend/.env."
            ),
        )

    # Identification des banques
    companies = await asyncio.gather(
        get_company(bank_a),
        get_company(bank_b),
    )

    # Reutilisation du cache XBRL
    # deja implemente dans history.py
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
                    client,
                    companies[0]["cik"],
                ),
                load_company_facts(
                    client,
                    companies[1]["cik"],
                ),
            )

    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="SEC XBRL retrieval failed.",
        ) from exc

    # Calculs deterministes en Python
    metrics_a = compute_metrics(
        facts_a,
        year,
    )

    metrics_b = compute_metrics(
        facts_b,
        year,
    )

    # Le statut est partiel si une metrique
    # est indisponible pour une banque.
    complete = all(
        metrics_a[key] is not None
        and metrics_b[key] is not None
        for key in ("roa", "roe", "nii")
    )

    return {
        "year": year,
        "period_type": "annual",
        "methodology": {
            "roa": (
                "NetIncomeLoss / average(Assets "
                "at prior and current year-end) × 100"
            ),
            "roe": (
                "NetIncomeLoss / average("
                "StockholdersEquity at prior and "
                "current year-end) × 100"
            ),
            "nii": (
                "us-gaap:InterestIncomeExpenseNet"
            ),
            "caution": (
                "ROA/ROE are two-point estimates, "
                "not official bank-reported ratios. "
                "Latest qualifying filings may "
                "include restatements."
            ),
        },
        "bank_a": {
            "ticker": bank_a,
            "name": companies[0]["name"],
            "metrics": metrics_a,
        },
        "bank_b": {
            "ticker": bank_b,
            "name": companies[1]["name"],
            "metrics": metrics_b,
        },
        "status": (
            "success" if complete else "partial"
        ),
    }
