
import os
import re
from pathlib import Path

from corpus_mode import frozen, require_live
import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException

from companyfacts_cache import cik_code, load_facts
from filing_discovery import BANKS

load_dotenv(Path(__file__).resolve().with_name(".env"))

router = APIRouter(prefix="/api/sec", tags=["SEC EDGAR"])

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


@router.get("/company/{ticker}")
async def get_company(ticker: str):
    ticker = ticker.strip().upper()

    if not re.fullmatch(r"[A-Z0-9.-]{1,12}", ticker):
        raise HTTPException(
            status_code=400,
            detail="Symbole boursier invalide."
        )

    user_agent = os.getenv("SEC_USER_AGENT", "")

    if not frozen() and (not user_agent or "example.com" in user_agent):
        raise HTTPException(
            status_code=503,
            detail="Configure SEC_USER_AGENT dans backend/.env."
        )

    if ticker in BANKS:
        bank = BANKS[ticker]
        cik = cik_code(bank["cik"])
        return {"ticker": ticker, "name": bank["name"], "cik": cik,
                "source": f"https://data.sec.gov/submissions/CIK{cik}.json"}

    require_live()
    try:
        async with httpx.AsyncClient(
            timeout=30,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json",
            }
        ) as client:
            response = await client.get(TICKERS_URL)
            response.raise_for_status()
            companies = response.json()

    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Impossible de récupérer les données SEC."
        ) from exc

    for company in companies.values():
        if company["ticker"].upper() == ticker:
            return {
                "ticker": company["ticker"],
                "name": company["title"],
                "cik": str(company["cik_str"]).zfill(10),
                "source": TICKERS_URL,
            }

    raise HTTPException(
        status_code=404,
        detail=f"Entreprise {ticker} introuvable dans la SEC."
    )


@router.get("/filings/{ticker}")
async def get_bank_filings(ticker: str):
    # Récupérer l'identité officielle de la banque
    company = await get_company(ticker)
    cik = company["cik"]

    # API officielle des déclarations SEC
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"

    user_agent = os.getenv("SEC_USER_AGENT", "")

    require_live()
    try:
        async with httpx.AsyncClient(
            timeout=30,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json",
            },
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()

    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Impossible de récupérer les rapports SEC."
        ) from exc

    recent = data.get("filings", {}).get("recent", {})

    reports = []

    for i, form in enumerate(recent.get("form", [])):
        # Conserver uniquement les rapports financiers
        if form not in ["10-K", "10-Q"]:
            continue

        accession = recent["accessionNumber"][i]
        document = recent["primaryDocument"][i]

        # Construire le lien officiel du rapport
        accession_clean = accession.replace("-", "")

        report_url = (
            f"https://www.sec.gov/Archives/edgar/data/"
            f"{int(cik)}/{accession_clean}/{document}"
        )

        reports.append({
            "form": form,
            "filing_date": recent["filingDate"][i],
            "report_date": recent["reportDate"][i],
            "accession_number": accession,
            "document_url": report_url,
        })

        # Première version : huit rapports
        if len(reports) >= 8:
            break

    return {
        "bank": company["name"],
        "ticker": company["ticker"],
        "cik": cik,
        "total_returned": len(reports),
        "reports": reports,
    }


from datetime import date


@router.get("/financials/{ticker}")
async def get_bank_financials(ticker: str, year: int = 2025):
    if year < 2009 or year > date.today().year:
        raise HTTPException(
            status_code=400,
            detail="Année invalide."
        )

    company = await get_company(ticker)
    cik = company["cik"]

    url = (
        "https://data.sec.gov/api/xbrl/companyfacts/"
        f"CIK{cik}.json"
    )

    try:
        async with httpx.AsyncClient(
            timeout=40,
            headers={
                "User-Agent": os.getenv("SEC_USER_AGENT",""),
                "Accept": "application/json",
            },
        ) as client:
            if company["ticker"] in BANKS and 2020 <= year <= 2025:
                data = await load_facts(client, cik)
            else:
                require_live()
                response = await client.get(url)
                response.raise_for_status()
                data = response.json()

    except (httpx.HTTPError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Erreur de récupération XBRL SEC."
        ) from exc

    gaap = data.get("facts", {}).get("us-gaap", {})

    indicators = {
        "total_assets": "Assets",
        "total_liabilities": "Liabilities",
        "net_income": "NetIncomeLoss",
    }

    results = {}

    for name, tag in indicators.items():
        observations = (
            gaap.get(tag, {})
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

            if name == "net_income":
                if "start" not in fact:
                    continue

                duration = (
                    date.fromisoformat(fact["end"])
                    - date.fromisoformat(fact["start"])
                ).days

                if not 330 <= duration <= 380:
                    continue
            elif "start" in fact:
                continue

            valid.append(fact)

        if valid:
            latest = max(
                valid,
                key=lambda item: (
                    item.get("filed", ""),
                    item.get("accn", ""),
                ),
            )

            results[name] = {
                "value": latest["val"],
                "unit": "USD",
                "period_start": latest.get("start"),
                "period_end": latest["end"],
                "filed": latest["filed"],
                "accession_number": latest["accn"],
                "taxonomy": "us-gaap",
                "concept": tag,
            }
        else:
            results[name] = None

    return {
        "bank": company["name"],
        "ticker": company["ticker"],
        "year": year,
        "currency": "USD",
        "financials": results,
        "source": url,
    }
