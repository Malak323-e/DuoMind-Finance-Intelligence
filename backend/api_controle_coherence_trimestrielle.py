"""DuoMind — controle de coherence des versions annuelles et trimestrielles.

Nouvelle route en lecture seule : GET /api/finance/quality/reconciliation?bank=WFC&year=2021
Elle ne modifie pas les valeurs existantes et ne constitue pas un audit externe SEC.
"""

import os
from datetime import date

from corpus_mode import frozen
import httpx
from fastapi import APIRouter, HTTPException

from advanced_analytics import find_annual_fact
from comparison import SUPPORTED_BANKS
from history import load_company_facts
from quarterly import extract_quarter, find_fact
from sec_client import get_company

router = APIRouter(prefix="/api/finance/quality", tags=["Data Quality"])


def describe_source(fact, *, selected_by_advanced=False):
    """Expose uniquement des identifiants publics de depot SEC."""
    if fact is None:
        return None
    if selected_by_advanced:
        return {
            "accession_number": fact.get("accession_number"),
            "filed": fact.get("filed"),
        }
    return {
        "accession_number": fact.get("accn"),
        "filed": fact.get("filed"),
    }


def assess_company_year(company_facts: dict, year: int) -> dict:
    """Decompose les ecarts sans recalculer les valeurs du dashboard."""
    start = date(year, 1, 1).isoformat()
    end = date(year, 12, 31).isoformat()
    nine_month_end = date(year, 9, 30).isoformat()

    fy_for_q4 = find_fact(
        company_facts, "NetIncomeLoss",
        year=year, form="10-K", period="FY", start=start, end=end,
    )
    latest_fy = find_annual_fact(
        company_facts, "NetIncomeLoss", year, instant=False,
    )
    q3_ytd = find_fact(
        company_facts, "NetIncomeLoss",
        year=year, form="10-Q", period="Q3", start=start,
        end=nine_month_end,
    )
    quarters = [
        extract_quarter(company_facts, "net_income", year, quarter)
        for quarter in (1, 2, 3, 4)
    ]

    fy_original_value = fy_for_q4.get("val") if fy_for_q4 else None
    fy_latest_value = latest_fy.get("value") if latest_fy else None
    nine_month_value = q3_ytd.get("val") if q3_ytd else None

    quarterly_values = [
        item.get("value") if item is not None else None
        for item in quarters
    ]

    first_three_sum = (
        sum(quarterly_values[:3])
        if all(value is not None for value in quarterly_values[:3])
        else None
    )
    full_quarters_sum = (
        sum(quarterly_values)
        if all(value is not None for value in quarterly_values)
        else None
    )

    def difference(left, right):
        return left - right if left is not None and right is not None else None

    gap_interim = difference(first_three_sum, nine_month_value)
    gap_annual = difference(fy_original_value, fy_latest_value)
    gap_total = difference(full_quarters_sum, fy_latest_value)
    expected_gap = (
        gap_interim + gap_annual
        if gap_interim is not None and gap_annual is not None
        else None
    )
    decomposition_valid = (
        gap_total == expected_gap
        if gap_total is not None and expected_gap is not None
        else None
    )

    if None in (fy_original_value, fy_latest_value, nine_month_value,
                first_three_sum, full_quarters_sum):
        status = "SOURCE_INCOMPLETE"
        explanation = "Une ou plusieurs observations SEC n'ont pas ete trouvees."
    elif not decomposition_valid:
        status = "CHECK_CALCULATION"
        explanation = "La decomposition des ecarts ne se reconcilie pas."
    elif gap_interim == 0 and gap_annual == 0:
        status = "COHERENT_SOURCES_INTERNES"
        explanation = "Pas d'ecart arithmetique detecte; aucune certification externe."
    else:
        status = "REVIEW_DIFFERENT_REPORTING_VERSIONS"
        issues = []
        if gap_annual:
            issues.append("FY du calcul Q4 different du FY comparatif le plus recent")
        if gap_interim:
            issues.append("Somme Q1-Q3 differente du cumul neuf mois")
        explanation = "; ".join(issues) + ". Verifier les publications et notes."

    return {
        "status": status,
        "review_required": status != "COHERENT_SOURCES_INTERNES",
        "metric": "net_income",
        "year": year,
        "unit": "USD",
        "fy_for_q4_usd": fy_original_value,
        "fy_latest_comparative_usd": fy_latest_value,
        "q1_q2_q3_sum_usd": first_three_sum,
        "q3_nine_month_ytd_usd": nine_month_value,
        "q1_q2_q3_q4_sum_usd": full_quarters_sum,
        "gap_q1_q3_vs_9m_usd": gap_interim,
        "gap_fy_for_q4_vs_latest_usd": gap_annual,
        "gap_quarters_vs_latest_fy_usd": gap_total,
        "decomposition_valid": decomposition_valid,
        "quarterly_methods": [
            item.get("method") if item is not None else None
            for item in quarters
        ],
        "sources": {
            "fy_for_q4": describe_source(fy_for_q4),
            "fy_latest": describe_source(latest_fy, selected_by_advanced=True),
            "q3_nine_month": describe_source(q3_ytd),
        },
        "explanation": explanation,
        "warning": "Controle de coherence entre publications, pas certification SEC.",
    }


@router.get("/reconciliation")
async def reconciliation_quality(bank: str = "WFC", year: int = 2021):
    bank = bank.strip().upper()
    if bank not in SUPPORTED_BANKS:
        raise HTTPException(status_code=400, detail="Banque non prise en charge.")
    if year not in range(2020, 2026):
        raise HTTPException(status_code=400, detail="Choisir 2020 a 2025.")

    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not frozen() and (not user_agent or "example.com" in user_agent):
        raise HTTPException(status_code=503, detail="SEC_USER_AGENT absent dans .env.")

    company = await get_company(bank)
    try:
        async with httpx.AsyncClient(
            timeout=60,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
        ) as client:
            company_facts = await load_company_facts(client, company["cik"])
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Erreur de lecture SEC XBRL.") from exc

    return {
        "bank": bank,
        "company_name": company["name"],
        "quality": assess_company_year(company_facts, year),
    }
