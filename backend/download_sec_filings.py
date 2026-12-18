r"""DuoMind: download original SEC 10-K primary HTML documents from the discovery catalogue.

Run from backend/ (PowerShell):
  .\.venv\Scripts\python.exe download_sec_filings.py --bank JPM --start-year 2020 --end-year 2021
  .\.venv\Scripts\python.exe download_sec_filings.py --bank ALL --start-year 2020 --end-year 2025

This is a *downloader*, NOT a financial metric validator. It preserves accession
numbers in cache filenames and records SHA-256 hashes for provenance.
"""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
CATALOGUE_PATH = ROOT / "data" / "filings_all_2020_2025.json"
DOWNLOAD_DIR = ROOT / ".cache" / "sec_filings_catalogue"
AUDIT_DIR = ROOT / "data"
BANKS = ("JPM", "BAC", "WFC", "C", "GS", "MS")
RETRY_CODES = {429, 500, 502, 503, 504}
MAX_FILE_BYTES = 50 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_catalogue() -> list[dict]:
    if not CATALOGUE_PATH.is_file():
        raise FileNotFoundError(
            f"Catalogue absent : {CATALOGUE_PATH}\n"
            "Lance d'abord filing_discovery.py --bank ALL --start-year 2020 --end-year 2025"
        )
    payload = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload.get("filings"), list):
        raise ValueError("Le catalogue doit contenir une liste 'filings'.")
    return payload["filings"]


def valid_record(row: dict) -> tuple[str, int, str, str]:
    ticker = row.get("ticker")
    year = row.get("fiscal_year")
    accession = row.get("accession_number")
    url = row.get("document_url")
    if ticker not in BANKS or not isinstance(year, int):
        raise ValueError("Banque ou annee incorrecte")
    if row.get("status") != "found" or row.get("form") != "10-K":
        raise ValueError("Le rapport 10-K est absent du catalogue")
    if not isinstance(accession, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Accession number incorrect")
    if not isinstance(url, str):
        raise ValueError("URL de rapport absente")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "www.sec.gov" or not parsed.path.startswith("/Archives/edgar/data/"):
        raise ValueError("URL hors des archives officielles de la SEC")
    return ticker, year, accession, url


async def download_one(client: httpx.AsyncClient, url: str, destination: Path) -> tuple[str, int, str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(destination.suffix + ".part")
    for attempt in range(3):
        await asyncio.sleep(0.6)  # sequential: well below SEC fair-access threshold
        try:
            async with client.stream("GET", url) as response:
                if response.status_code in RETRY_CODES:
                    if attempt < 2:
                        await asyncio.sleep(2 ** (attempt + 1))
                        continue
                    response.raise_for_status()
                if response.status_code == 403:
                    raise RuntimeError(
                        "HTTP 403 (SEC). Verifie SEC_USER_AGENT et arrete les telechargements; "
                        "n'essaie pas de contourner les controles de la SEC."
                    )
                response.raise_for_status()
                announced_size = int(response.headers.get("content-length", "0") or "0")
                if announced_size > MAX_FILE_BYTES:
                    raise ValueError("Rapport de plus de 50 Mo: intervention manuelle requise")

                first = b""
                size = 0
                digest = hashlib.sha256()
                with tmp.open("wb") as out:
                    async for chunk in response.aiter_bytes(65536):
                        size += len(chunk)
                        if size > MAX_FILE_BYTES:
                            raise ValueError("Document trop volumineux (>50 Mo)")
                        if len(first) < 4096:
                            first += chunk[:4096 - len(first)]
                        out.write(chunk)
                        digest.update(chunk)

                preview = first.decode("utf-8", errors="ignore").lower()
                if size < 500 or "<html" not in preview:
                    raise ValueError("Reponse inattendue: document non HTML (ou page d'erreur)")
                if any(token in preview for token in ("request rate threshold exceeded", "access denied")):
                    raise RuntimeError("La SEC a bloque la requete: aucun fichier conserve")
                tmp.replace(destination)
                return "downloaded", size, digest.hexdigest()
        except (httpx.TimeoutException, httpx.TransportError):
            if attempt == 2:
                raise
            await asyncio.sleep(2 ** (attempt + 1))
        finally:
            if tmp.exists():
                tmp.unlink()
    raise RuntimeError("Echec du telechargement")


async def main():
    parser = argparse.ArgumentParser(description="Telecharger les 10-K a partir du catalogue DuoMind")
    parser.add_argument("--bank", choices=("ALL", *BANKS), default="JPM")
    parser.add_argument("--start-year", type=int, default=2020)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--max-files", type=int, default=0, help="0 signifie sans limite")
    parser.add_argument("--force", action="store_true", help="Re-telecharger aussi les fichiers en cache")
    args = parser.parse_args()
    if not 2020 <= args.start_year <= args.end_year <= 2025 or args.max_files < 0:
        parser.error("Choisir des annees entre 2020 et 2025, et max-files >= 0")

    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent or "example.com" in user_agent.lower():
        parser.error("Definis SEC_USER_AGENT avec un contact dans backend/.env")

    rows = read_catalogue()
    selected = [
        row for row in rows
        if (args.bank == "ALL" or row.get("ticker") == args.bank)
        and args.start_year <= row.get("fiscal_year", -1) <= args.end_year
    ]
    selected.sort(key=lambda x: (x["ticker"], x["fiscal_year"]))
    if args.max_files:
        selected = selected[:args.max_files]
    if not selected:
        raise SystemExit("Aucun rapport pour cette selection")

    results = []
    headers = {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=25), follow_redirects=True, headers=headers) as client:
        for row in selected:
            bank = row["ticker"]
            year = row["fiscal_year"]
            record = {"ticker": bank, "fiscal_year": year, "accession_number": row.get("accession_number", ""),
                      "document_url": row.get("document_url", ""), "status": "", "size_bytes": "", "sha256": "", "local_path": "", "error": ""}
            try:
                bank, year, accession, url = valid_record(row)
                destination = DOWNLOAD_DIR / f"{bank}_{year}_{accession.replace('-', '')}.html"
                if destination.is_file() and destination.stat().st_size > 500 and not args.force:
                    status, size, digest = "cached", destination.stat().st_size, sha256_file(destination)
                else:
                    status, size, digest = await download_one(client, url, destination)
                record.update(status=status, size_bytes=size, sha256=digest, local_path=str(destination))
                print(f"{bank} FY{year}: {status} ({size / (1024 * 1024):.1f} Mo)")
            except (ValueError, RuntimeError, httpx.HTTPError, OSError) as exc:
                record.update(status="error", error=str(exc))
                print(f"{bank} FY{year}: ERROR - {exc}")
                if "HTTP 403" in str(exc):
                    results.append(record)
                    break
            results.append(record)

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    file_name = f"download_audit_{args.bank.lower()}_{args.start_year}_{args.end_year}.csv"
    audit_path = AUDIT_DIR / file_name
    with audit_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    good = sum(item["status"] in ("downloaded", "cached") for item in results)
    print(f"\nFichiers disponibles: {good}/{len(selected)} demandes")
    print(f"Audit: {audit_path}")
    if good != len(selected):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
