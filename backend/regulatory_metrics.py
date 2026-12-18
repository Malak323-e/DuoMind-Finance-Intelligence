
from fastapi import APIRouter, HTTPException

from comparison import SUPPORTED_BANKS


router = APIRouter(
    prefix="/api/finance",
    tags=["Regulatory Banking Intelligence"],
)

# =====================================
# OFFICIAL SEC 10-K FILINGS
# =====================================


FILINGS = {
    "JPM": {
        2024: {
            "url": (
                "https://www.sec.gov/Archives/edgar/data/"
                "19617/000001961725000270/jpm-20241231.htm"
            ),
            "accession": "0000019617-25-000270",
            "filed": "2025-02-14",
        },
        2025: {
            "url": (
                "https://www.sec.gov/Archives/edgar/data/"
                "19617/000162828026008131/jpm-20251231.htm"
            ),
            "accession": "0001628280-26-008131",
            "filed": "2026-02-13",
        },
    },
    "BAC": {
        2024: {
            "url": (
                "https://www.sec.gov/Archives/edgar/data/"
                "70858/000007085825000139/bac-20241231.htm"
            ),
            "accession": "0000070858-25-000139",
            "filed": "2025-02-25",
        },
        2025: {
            "url": (
                "https://investor.bankofamerica.com/"
                "regulatory-and-other-filings/"
                "select-sec-filings/content/"
                "0000070858-26-000157/bac-20251231.htm"
            ),
            "accession": "0000070858-26-000157",
            "filed": "2026-02-25",
        },
    },
}


# =====================================
# VERIFIED REPORTED METRICS
# Initial reference set: FY 2024-2025
# Values expressed in percent.
# =====================================

REGULATORY_DATA = {
    "JPM": {
        2024: {
            "nim": 2.63,
            "cet1": 15.7,
        },
        2025: {
            "nim": 2.50,
            "cet1": 14.6,
        },
    },
    "BAC": {
        2024: {
            "nim": 1.95,
            "cet1": 11.9,
        },
        2025: {
            "nim": 2.01,
            "cet1": 11.4,
        },
    },
}

# =====================================
# FINANCIAL METRIC DEFINITIONS
# =====================================

METADATA = {
    "nim": {
        "label": "Net Interest Yield",
        "unit": "%",
        "category": "profitability",
        "period_type": "annual",
        "definitions": {
            "JPM": (
                "Net yield on average interest-earning "
                "assets, managed/FTE basis."
            ),
            "BAC": (
                "Net interest yield on average "
                "earning assets, FTE basis."
            ),
        },
        "comparison_note": (
            "The banks use institution-specific "
            "FTE and managed-basis adjustments. "
            "Figures should be compared with "
            "methodological caution."
        ),
    },
    "cet1": {
        "label": "CET1 Capital Ratio",
        "unit": "%",
        "category": "capital_adequacy",
        "period_type": "instant",
        "definition": (
            "Common Equity Tier 1 capital divided "
            "by standardized risk-weighted assets."
        ),
        "regulatory_approach": "Standardized",
        "scope": "Consolidated bank holding company",
    },
}

TABLES = {
    "JPM": {
        "nim": (
            "Net interest income, net yield, "
            "and noninterest revenue excluding Markets"
        ),
        "cet1": (
            "Capital ratios - Standardized"
        ),
    },
    "BAC": {
        "nim": (
            "Net Interest Income / "
            "Net interest yield"
        ),
        "cet1": (
            "Regulatory Capital under Basel 3"
        ),
    },
}


# =====================================
# REFERENCE VS. PILOT COVERAGE (STEP 46.12)
# The pilot is served by a separate read-only API.
# Never silently merge provisional pilot ratios into this reference set.
# =====================================

REFERENCE_BANKS = ("JPM", "BAC")
REFERENCE_YEARS = (2024, 2025)
PILOT_BANKS = ("WFC", "C")
PILOT_YEARS = tuple(range(2020, 2026))


def unavailable_reference_reason(bank_a: str, bank_b: str, year: int) -> str:
    """Explain lack of paired reference coverage without implying missing SEC data."""
    banks_outside = [
        bank for bank in (bank_a, bank_b)
        if bank not in REFERENCE_BANKS
    ]
    if banks_outside:
        missing = ", ".join(banks_outside)
        return (
            f"{missing} outside this curated reference set. "
            "This module contains JPM and BAC values for FY2024-FY2025 only. "
            "WFC and C have a separate SEC audit pilot for FY2020-FY2025 "
            "below; those data are provisional and not certified. "
            "Do not merge the two methodologies."
        )
    if year not in REFERENCE_YEARS:
        return (
            f"FY{year} outside this curated reference set: "
            "JPM and BAC reference values cover FY2024-FY2025 only. "
            "No direct comparison is available here for this year."
        )
    return (
        "This metric is not available for both banks in the curated "
        "JPM/BAC FY2024-FY2025 reference set."
    )


# =====================================
# BUILD A TRACEABLE FINANCIAL FACT
# =====================================

def get_regulatory_fact(
    ticker: str,
    year: int,
    metric: str,
):
    values = REGULATORY_DATA.get(
        ticker, {}
    ).get(year)

    if not values:
        return None

    value = values.get(metric)

    if value is None:
        return None

    filing = FILINGS[ticker][year]
    metadata = METADATA[metric]

    return {
        "metric": metric,
        "label": metadata["label"],
        "value_pct": value,
        "unit": "%",
        "year": year,
        "period_end": f"{year}-12-31",
        "method": "reported_from_10k_table",
        "extraction_status": "manually_verified",
        "definition": (
            metadata.get("definitions", {}).get(ticker)
            if metric == "nim"
            else metadata["definition"]
        ),
        "source": {
            "form": "10-K",
            "accession_number": filing["accession"],
            "filed": filing["filed"],
            "url": filing["url"],
            "table": TABLES[ticker][metric],
        },
    }


# =====================================
# COMPARE TWO BANKS
# =====================================

@router.get("/regulatory")
async def compare_regulatory_metrics(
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
            detail="Select two different banks.",
        )

    if not 2020 <= year <= 2025:
        raise HTTPException(
            status_code=400,
            detail="Choose a year from 2020 to 2025.",
        )

    results = []

    for metric in ("nim", "cet1"):
        fact_a = get_regulatory_fact(
            bank_a, year, metric
        )
        fact_b = get_regulatory_fact(
            bank_b, year, metric
        )

        if fact_a is None or fact_b is None:
            results.append({
                "metric": metric,
                "label": METADATA[metric]["label"],
                "status": "unavailable",
                "bank_a": fact_a,
                "bank_b": fact_b,
                "reason": unavailable_reference_reason(
                    bank_a, bank_b, year
                ),
            })
            continue

        results.append({
            "metric": metric,
            "label": METADATA[metric]["label"],
            "status": "available",
            "bank_a": fact_a,
            "bank_b": fact_b,
            "difference_pp": None,
            "comparability": {"allowed": False,
                              "reason": "Définitions, périmètres et méthodes non démontrés comme comparables par des preuves structurées revues."},
            "metadata": METADATA[metric],
        })

    complete = all(
        result["status"] == "available" and result["comparability"]["allowed"]
        for result in results
    )

    return {
        "project": "DuoMind Finance Intelligence",
        "module": "Regulatory Banking Intelligence",
        "year": year,
        "bank_a": bank_a,
        "bank_b": bank_b,
        "comparison": results,
        "status": (
            "success" if complete else "partial"
        ),
        "coverage": {
            # Original fields kept for backward compatibility.
            "verified_banks": list(REFERENCE_BANKS),
            "verified_years": list(REFERENCE_YEARS),
            "dataset_type": "manually_curated_reference",
            "pilot": {
                "banks": list(PILOT_BANKS),
                "years": list(PILOT_YEARS),
                "dataset_type": "local_sec_audit_staging",
                "endpoint": "/api/indicators/nim-cet1",
                "certified": False,
            },
        },
        "note": (
            "JPM/BAC FY2024-FY2025 values come from a manually curated "
            "reported 10-K reference dataset, not automatic extraction. "
            "WFC/C FY2020-FY2025 values are served separately by the "
            "read-only SEC audit pilot, with review flags and no certification. "
            "The two datasets are not interchangeable."
        ),
    }
