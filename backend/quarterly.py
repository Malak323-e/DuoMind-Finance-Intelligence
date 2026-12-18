
import asyncio
import os
from datetime import date

from corpus_mode import frozen
import httpx
from fastapi import APIRouter, HTTPException

from comparison import METRICS, SUPPORTED_BANKS
from history import load_company_facts
from sec_client import get_company


router = APIRouter(
    prefix="/api/finance",
    tags=["Quarterly Banking Analysis"],
)

CONCEPTS = {
    "total_assets": "Assets",
    "total_liabilities": "Liabilities",
    "net_income": "NetIncomeLoss",
    "shareholders_equity": "StockholdersEquity",
    "deposits": "Deposits",
    "net_loans": "LoansAndLeasesReceivableNetReportedAmount",
    "net_interest_income": "InterestIncomeExpenseNet",
    "interest_income": "InterestAndDividendIncomeOperating",
    "interest_expense": "InterestExpenseOperating",
    "revenue_net_of_interest": "RevenuesNetOfInterestExpense",
    "noninterest_income": "NoninterestIncome",
    "noninterest_expense": "NoninterestExpense",
    "pretax_income": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "provision": "ProvisionForLoanLeaseAndOtherLosses",
}
QUARTERLY_METRICS = {
    **METRICS,
    "shareholders_equity": "Shareholders' Equity",
    "deposits": "Deposits",
    "net_loans": "Loans and Leases Receivable, Net",
    "net_interest_income": "Net Interest Income",
    "interest_income": "Interest and Dividend Income, Operating",
    "interest_expense": "Interest Expense, Operating",
    "revenue_net_of_interest": "Revenue Net of Interest Expense",
    "noninterest_income": "Noninterest Income",
    "noninterest_expense": "Noninterest Expense",
    "pretax_income": "Pretax Income",
    "provision": "Provision for Credit Losses",
}
INSTANT_METRICS = {"total_assets", "total_liabilities", "shareholders_equity", "deposits", "net_loans"}


# =====================================
# 1. DATES DES TRIMESTRES
# =====================================

def quarter_dates(year: int, quarter: int):
    starts = [
        (1, 1),
        (4, 1),
        (7, 1),
        (10, 1),
    ]

    ends = [
        (3, 31),
        (6, 30),
        (9, 30),
        (12, 31),
    ]

    start = date(
        year, *starts[quarter - 1]
    ).isoformat()

    end = date(
        year, *ends[quarter - 1]
    ).isoformat()

    return start, end


# =====================================
# 2. RECHERCHER UNE VALEUR XBRL
# =====================================

def find_fact(
    company_facts: dict,
    tag: str,
    *,
    year: int,
    form: str,
    period: str,
    start: str | None,
    end: str,
):
    observations = (
        company_facts
        .get("facts", {})
        .get("us-gaap", {})
        .get(tag, {})
        .get("units", {})
        .get("USD", [])
    )

    candidates = [
        fact
        for fact in observations
        if fact.get("form") == form
        and fact.get("fy") == year
        and fact.get("fp") == period
        and fact.get("end") == end
        and fact.get("start") == start
        and isinstance(
            fact.get("val"), (int, float)
        )
    ]

    if not candidates:
        return None

    return max(
        candidates,
        key=lambda fact: (
            fact.get("filed", ""),
            fact.get("accn", ""),
        ),
    )


# =====================================
# 3. TRAÇABILITE DES SOURCES
# =====================================

def provenance(fact: dict):
    return {
        "form": fact["form"],
        "accession_number": fact["accn"],
        "filed": fact["filed"],
        "period_start": fact.get("start"),
        "period_end": fact["end"],
    }


def assemble(
    value,
    method,
    sources,
    period_start,
    period_end,
):
    return {
        "value": value,
        "billions": round(value / 1e9, 3),
        "unit": "USD",
        "method": method,
        "period_start": period_start,
        "period_end": period_end,
        "quality_status": "review_required" if method.startswith("derived") else "reported",
        "warning": ("Calcul par différence de dépôts : les versions comptables et retraitements "
                    "doivent être rapprochés avant comparaison ou certification."
                    if method.startswith("derived") else None),
        "sources": [
            provenance(source)
            for source in sources
        ],
    }


# =====================================
# 4. EXTRACTION TRIMESTRIELLE
# =====================================

def _extract_quarter_companyfacts(
    company_facts: dict,
    metric: str,
    year: int,
    quarter: int,
):
    tag = CONCEPTS[metric]
    start, end = quarter_dates(year, quarter)

    form = (
        "10-K" if quarter == 4 else "10-Q"
    )

    fiscal_period = (
        "FY" if quarter == 4
        else f"Q{quarter}"
    )

    # BILAN :
    # Actifs et passifs sont des valeurs
    # instantanees a la fin du trimestre.

    if metric in INSTANT_METRICS:
        instant = find_fact(
            company_facts,
            tag,
            year=year,
            form=form,
            period=fiscal_period,
            start=None,
            end=end,
        )

        if instant is None:
            return None

        return assemble(
            instant["val"],
            "reported_instant",
            [instant],
            None,
            end,
        )

    # RESULTAT NET Q1, Q2, Q3 :
    # Chercher une valeur couvrant
    # exactement trois mois.

    if quarter <= 3:
        direct = find_fact(
            company_facts,
            tag,
            year=year,
            form="10-Q",
            period=fiscal_period,
            start=start,
            end=end,
        )

        if direct is not None:
            return assemble(
                direct["val"],
                "reported_3_months",
                [direct],
                start,
                end,
            )

        # Si la valeur sur trois mois manque,
        # essayer la difference entre cumuls.

        if quarter >= 2:
            _, previous_end = quarter_dates(
                year, quarter - 1
            )

            current_ytd = find_fact(
                company_facts,
                tag,
                year=year,
                form="10-Q",
                period=fiscal_period,
                start=f"{year}-01-01",
                end=end,
            )

            previous_ytd = find_fact(
                company_facts,
                tag,
                year=year,
                form="10-Q",
                period=f"Q{quarter - 1}",
                start=f"{year}-01-01",
                end=previous_end,
            )

            if (
                current_ytd is not None
                and previous_ytd is not None
            ):
                return assemble(
                    current_ytd["val"]
                    - previous_ytd["val"],
                    "derived_ytd_difference",
                    [current_ytd, previous_ytd],
                    start,
                    end,
                )

        return None

    # RESULTAT NET Q4 :
    # Annuel (10-K) - neuf mois (10-Q Q3).

    annual = find_fact(
        company_facts,
        tag,
        year=year,
        form="10-K",
        period="FY",
        start=f"{year}-01-01",
        end=end,
    )

    _, q3_end = quarter_dates(year, 3)

    nine_months = find_fact(
        company_facts,
        tag,
        year=year,
        form="10-Q",
        period="Q3",
        start=f"{year}-01-01",
        end=q3_end,
    )

    if annual is None or nine_months is None:
        return None

    return assemble(
        annual["val"] - nine_months["val"],
        "derived_annual_minus_9m",
        [annual, nine_months],
        start,
        end,
    )


def extract_quarter(company_facts: dict, metric: str, year: int, quarter: int, ticker: str | None = None):
    result = _extract_quarter_companyfacts(company_facts, metric, year, quarter)
    if result is not None:
        result["concept"] = f"us-gaap:{CONCEPTS[metric]}"
        return result
    if ticker:
        from duomind_analyst.quarterly_local import exact_quarter
        local = exact_quarter(ticker, year, quarter, f"us-gaap:{CONCEPTS[metric]}",
                              "instant" if metric in INSTANT_METRICS else "flow")
        if local is not None:
            return local
        from duomind_analyst.quarterly_pilot import extract_pilot
        return extract_pilot(ticker, metric, year, quarter)
    return None


# =====================================
# 5. API DE COMPARAISON TRIMESTRIELLE
# =====================================

@router.get("/quarterly")
async def compare_quarterly(
    bank_a: str = "JPM",
    bank_b: str = "BAC",
    year: int = 2025,
    quarter: int = 1,
):
    bank_a = bank_a.strip().upper()
    bank_b = bank_b.strip().upper()

    if (
        bank_a not in SUPPORTED_BANKS
        or bank_b not in SUPPORTED_BANKS
    ):
        raise HTTPException(
            status_code=400,
            detail="Banque non supportée.",
        )

    if bank_a == bank_b:
        raise HTTPException(
            status_code=400,
            detail="Choisissez deux banques différentes.",
        )

    if (
        not 2020 <= year <= 2025
        or quarter not in (1, 2, 3, 4)
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Période autorisée : "
                "2020–2025, Q1–Q4."
            ),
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
            detail="SEC_USER_AGENT absent dans .env.",
        )

    # Identifier les banques
    company_a, company_b = await asyncio.gather(
        get_company(bank_a),
        get_company(bank_b),
    )

    # Utiliser le cache XBRL deja cree
    # dans history.py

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

    results = []

    for metric, label in QUARTERLY_METRICS.items():
        fact_a = extract_quarter(
            facts_a, metric, year, quarter, bank_a
        )

        fact_b = extract_quarter(
            facts_b, metric, year, quarter, bank_b
        )

        # Ne jamais inventer une valeur manquante.
        if fact_a is None or fact_b is None:
            results.append({
                "metric": metric,
                "label": label,
                "status": "partial" if fact_a is not None or fact_b is not None else "unavailable",
                "unit": "USD",
                "concept": CONCEPTS[metric],
                "period_start": quarter_dates(year, quarter)[0] if metric not in INSTANT_METRICS else None,
                "period_end": quarter_dates(year, quarter)[1],
                "bank_a": {"ticker": bank_a, **fact_a} if fact_a is not None else None,
                "bank_b": {"ticker": bank_b, **fact_b} if fact_b is not None else None,
                "difference_billions": None,
                "difference_pct": None,
                "reason": (
                    "Données trimestrielles insuffisantes "
                    "pour une ou deux banques."
                ),
            })
            continue

        # Verifier la comparabilite.
        context_a = (
            fact_a["period_start"],
            fact_a["period_end"],
            fact_a["unit"],
        )

        context_b = (
            fact_b["period_start"],
            fact_b["period_end"],
            fact_b["unit"],
        )

        if context_a != context_b or fact_a.get("concept") != fact_b.get("concept"):
            results.append({
                "metric": metric,
                "label": label,
                "status": "partial",
                "unit": "USD",
                "concept": CONCEPTS[metric],
                "period_start": fact_a["period_start"] if context_a == context_b else None,
                "period_end": quarter_dates(year, quarter)[1],
                "bank_a": {"ticker": bank_a, **fact_a},
                "bank_b": {"ticker": bank_b, **fact_b},
                "difference_billions": None,
                "difference_pct": None,
                "reason": (
                    "Périodes, unités ou concepts différents : comparabilité non démontrée."
                ),
            })
            continue

        difference = (
            fact_a["value"] - fact_b["value"]
        )

        difference_pct = (
            100 * difference / fact_b["value"]
            if fact_b["value"] > 0
            else None
        )

        results.append({
            "metric": metric,
            "label": label,
            "status": "available",
            "comparison_quality": "review_required",
            "unit": "USD",
            "concept": CONCEPTS[metric],
            "period_start": fact_a["period_start"],
            "period_end": fact_a["period_end"],
            "bank_a": {
                "ticker": bank_a,
                **fact_a,
            },
            "bank_b": {
                "ticker": bank_b,
                **fact_b,
            },
            "difference_billions": round(
                difference / 1e9, 3
            ),
            "difference_pct": (
                round(difference_pct, 2)
                if difference_pct is not None
                else None
            ),
        })

    complete = all(
        row["status"] == "available"
        for row in results
    )

    return {
        "project": "DuoMind Finance Intelligence",
        "period_type": "quarterly",
        "year": year,
        "quarter": quarter,
        "bank_a": {
            "ticker": bank_a,
            "name": company_a["name"],
        },
        "bank_b": {
            "ticker": bank_b,
            "name": company_b["name"],
        },
        "comparison": results,
        "status": (
            "success" if complete else "partial"
        ),
        "note": (
            "Q4 flows may be derived from annual minus nine-month results; "
            "reported accounting versions may differ and require review. "
            "Balance sheet values are period-end amounts."
        ),
    }


def _quarter_change(current: dict | None, previous: dict | None, *, metric: str | None = None, comparison: str | None = None) -> dict:
    if current is None or previous is None:
        return {"status": "unavailable", "reason": "Une des deux périodes est indisponible ou hors plage."}
    if metric is not None:
        try:
            if metric not in CONCEPTS or comparison not in {"qoq", "yoy"}:
                raise ValueError("Unknown metric or comparison")
            current_end = date.fromisoformat(current["period_end"])
            quarter = (current_end.month - 1) // 3 + 1
            expected_start, expected_end = quarter_dates(current_end.year, quarter)
            previous_year, previous_quarter = ((current_end.year - 1, quarter) if comparison == "yoy" else
                                               ((current_end.year - 1, 4) if quarter == 1 else (current_end.year, quarter - 1)))
            prior_start, prior_end = quarter_dates(previous_year, previous_quarter)
            is_instant = metric in INSTANT_METRICS
            allowed_methods = ({"reported_instant"} if is_instant else
                               {"reported_3_months", "reported_ixbrl_10q", "derived_ytd_difference", "derived_annual_minus_9m"})
            if (current_end.isoformat() != expected_end or previous["period_end"] != prior_end
                or current.get("period_start") != (None if is_instant else expected_start)
                or previous.get("period_start") != (None if is_instant else prior_start)
                or current.get("unit") != "USD" or previous.get("unit") != "USD"
                or current.get("concept") != previous.get("concept")
                or current.get("method") not in allowed_methods or previous.get("method") not in allowed_methods
                or not current.get("sources") or not previous.get("sources")):
                raise ValueError("Incompatible period, unit or missing source")
        except (KeyError, TypeError, ValueError):
            return {"status": "unavailable", "reason": "Périodes, unités ou sources incompatibles ou insuffisantes."}
    delta = current["value"] - previous["value"]
    baseline = previous["value"]
    return {
        "status": "review_required",
        "difference_billions": round(delta / 1e9, 3),
        "percent": round(delta / baseline * 100, 2) if baseline > 0 else None,
        "reason": ("Les dépôts peuvent contenir des versions ou retraitements différents ; "
                   "vérifier les sources. Pour une base nulle ou négative, le pourcentage n'est pas affiché."),
    }


@router.get("/quarterly/availability")
async def quarterly_availability(bank: str, year: int = 2025):
    """Per-bank XBRL coverage, independent of availability for another bank."""
    bank = bank.strip().upper()
    if bank not in SUPPORTED_BANKS or not 2020 <= year <= 2025:
        raise HTTPException(status_code=400, detail="Banque ou année non prise en charge.")
    user_agent = os.getenv("SEC_USER_AGENT", "")
    if not frozen() and (not user_agent or "example.com" in user_agent):
        raise HTTPException(status_code=503, detail="SEC_USER_AGENT absent dans .env.")
    company = await get_company(bank)
    try:
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": user_agent, "Accept": "application/json"}) as client:
            dataset = await load_company_facts(client, company["cik"])
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Erreur de récupération SEC XBRL.") from exc
    rows = []
    for metric, label in QUARTERLY_METRICS.items():
        quarters = []
        for quarter in range(1, 5):
            value = extract_quarter(dataset, metric, year, quarter, bank)
            quarters.append({"quarter": quarter, "status": value["quality_status"] if value else "unavailable", "fact": value})
        rows.append({"metric": metric, "label": label, "concept": CONCEPTS[metric],
                     "kind": "instant" if metric in INSTANT_METRICS else "flow", "quarters": quarters})
    return {"bank": bank, "year": year, "unit": "USD", "metrics": rows,
            "warning": "Une absence concerne uniquement le concept et les périodes recherchés ; "
                       "elle ne prouve pas que le rapport ne contient pas une autre définition. "
                       "Les valeurs calculées restent à revoir ; les intérêts comptabilisés ne sont pas des flux de trésorerie."}


@router.get("/quarterly/published-ratios")
def quarterly_published_ratios(bank: str, year: int, quarter: int):
    from duomind_analyst.quarterly_published_ratios import published_ratios
    bank = bank.strip().upper()
    if bank not in SUPPORTED_BANKS or not 2020 <= year <= 2025 or quarter not in (1, 2, 3, 4):
        raise HTTPException(status_code=400, detail="Banque ou période non prise en charge.")
    ratios = published_ratios(bank, year, quarter)
    return {"bank": bank, "year": year, "quarter": quarter, "ratios": ratios,
            "status": "partial" if ratios else "unavailable",
            "warning": "Les ratios absents n'ont pas été validés ; ne pas en déduire une absence dans les rapports."}


@router.get("/quarterly/history")
async def quarterly_history(bank_a: str, bank_b: str, metric: str = "net_income",
                            start_year: int = 2024, end_year: int = 2025):
    bank_a, bank_b = bank_a.strip().upper(), bank_b.strip().upper()
    if bank_a not in SUPPORTED_BANKS or bank_b not in SUPPORTED_BANKS or bank_a == bank_b:
        raise HTTPException(status_code=400, detail="Choisissez deux banques distinctes prises en charge.")
    if metric not in QUARTERLY_METRICS:
        raise HTTPException(status_code=400, detail="Indicateur trimestriel non pris en charge.")
    if not (2020 <= start_year <= end_year <= 2025):
        raise HTTPException(status_code=400, detail="Période autorisée : 2020–2025.")
    user_agent = os.getenv("SEC_USER_AGENT", "")
    if not frozen() and (not user_agent or "example.com" in user_agent):
        raise HTTPException(status_code=503, detail="SEC_USER_AGENT absent dans .env.")
    companies = await asyncio.gather(get_company(bank_a), get_company(bank_b))
    try:
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": user_agent, "Accept": "application/json"}) as client:
            datasets = await asyncio.gather(*(load_company_facts(client, company["cik"]) for company in companies))
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Erreur de récupération SEC XBRL.") from exc
    points = []
    by_period = {}
    for year in range(start_year, end_year + 1):
        for quarter in range(1, 5):
            values = [extract_quarter(cf, metric, year, quarter, ticker) for cf, ticker in zip(datasets, (bank_a, bank_b))]
            for ticker, value in zip((bank_a, bank_b), values):
                by_period[(ticker, year, quarter)] = value
            points.append({"year": year, "quarter": quarter, "bank_a": values[0], "bank_b": values[1]})
    for point in points:
        year, quarter = point["year"], point["quarter"]
        prior_year, prior_quarter = (year - 1, 4) if quarter == 1 else (year, quarter - 1)
        for side, ticker in (("bank_a", bank_a), ("bank_b", bank_b)):
            current = by_period[(ticker, year, quarter)]
            point[side + "_qoq"] = _quarter_change(current, by_period.get((ticker, prior_year, prior_quarter)), metric=metric, comparison="qoq")
            point[side + "_yoy"] = _quarter_change(current, by_period.get((ticker, year - 1, quarter)), metric=metric, comparison="yoy")
    return {"metric": metric, "label": QUARTERLY_METRICS[metric], "concept": CONCEPTS[metric],
            "unit": "USD", "bank_a": bank_a, "bank_b": bank_b, "points": points,
            "warning": "Données et variations non certifiées ; comparer les dépôts, périodes et retraitements. "
                       "Q4 de flux = exercice annuel moins cumul de neuf mois."}
