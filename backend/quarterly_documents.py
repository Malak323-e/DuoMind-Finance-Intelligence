"""Inventory cached SEC filings and collect original 10-Qs in bounded batches.

The existing SEC downloader supplies throttling, response checks and hashes.
No annual catalogue or original document is overwritten.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

from download_sec_filings import download_one, sha256_file
from filing_discovery import BANKS, CACHE_DIR

ROOT = Path(__file__).resolve().parent
QUARTER_DIR = ROOT / ".cache" / "sec_filings_quarterly"
ANNUAL_DIR = ROOT / ".cache" / "sec_filings_catalogue"
ENDS = {"03-31": 1, "06-30": 2, "09-30": 3}
PROGRESS = ROOT / "data" / "quarterly_collection_progress.json"


def cached_records(ticker: str) -> dict[tuple[int, int], dict]:
    cik = BANKS[ticker]["cik"]
    records: dict[tuple[int, int], list[dict]] = {}
    for path in sorted(CACHE_DIR.glob(f"CIK{cik:010d}*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            columns = payload.get("filings", {}).get("recent", payload)
            keys = ("form", "accessionNumber", "filingDate", "reportDate", "primaryDocument")
            if not all(isinstance(columns.get(k), list) for k in keys):
                continue
            if len({len(columns[k]) for k in keys}) != 1:
                continue
            for form, accession, filed, end, document in zip(*(columns[k] for k in keys)):
                if (form != "10-Q" or not isinstance(end, str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", end)
                    or not 2020 <= int(end[:4]) <= 2025 or end[5:] not in ENDS
                    or not isinstance(accession, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
                    or not isinstance(document, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.html?", document, re.I)):
                    continue
                key = (int(end[:4]), ENDS[end[5:]])
                records.setdefault(key, []).append({"ticker": ticker, "year": key[0], "quarter": key[1],
                    "end": end, "filed": filed, "accession": accession, "primary_document": document,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"})
        except (OSError, ValueError, AttributeError):
            continue
    return {key: min(rows, key=lambda row: (row["filed"], row["accession"])) for key, rows in records.items()}


def local_path(record: dict) -> Path:
    return QUARTER_DIR / f"{record['ticker']}_{record['year']}_Q{record['quarter']}_{record['accession'].replace('-', '')}.html"


def inventory() -> list[dict]:
    output = []
    try:
        catalogue = json.loads((ROOT / "data" / "filings_all_2020_2025.json").read_text(encoding="utf-8-sig"))
        annual_records = {(row.get("ticker"), row.get("fiscal_year")): row for row in catalogue.get("filings", [])
                          if row.get("status") == "found" and row.get("form") == "10-K"}
    except (OSError, ValueError, AttributeError):
        annual_records = {}
    for ticker in BANKS:
        records = cached_records(ticker)
        for year in range(2020, 2026):
            for quarter in (1, 2, 3):
                row = records.get((year, quarter))
                path = local_path(row) if row else None
                exists = bool(path and path.is_file() and not path.is_symlink())
                output.append({"bank": ticker, "period": f"{year} Q{quarter}", "form": "10-Q",
                    "metadata": "found" if row else "not_in_local_cache", "accession": row["accession"] if row else "",
                    "official_url": row["url"] if row else "", "local_html": "present" if exists else "not_found",
                    "sha256": sha256_file(path) if exists else ""})
            files = [p for p in ANNUAL_DIR.glob(f"{ticker}_{year}_*.html") if re.fullmatch(rf"{ticker}_{year}_\d{{18}}\.html", p.name)]
            annual = annual_records.get((ticker, year), {})
            accession = annual.get("accession_number") or ""
            matching = [p for p in files if accession and p.stem.endswith(accession.replace("-", ""))]
            output.append({"bank": ticker, "period": str(year), "form": "10-K", "metadata": "found" if annual else "not_in_local_catalogue",
                "accession": accession, "official_url": annual.get("document_url") or "",
                "local_html": "present" if matching else "unmatched_local_file" if files else "not_found",
                "sha256": sha256_file(matching[0]) if len(matching) == 1 else ""})
    return output


async def pilot() -> None:
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not agent or "@" not in agent or "example.com" in agent.lower():
        raise RuntimeError("SEC_USER_AGENT identifiable absent ; aucun téléchargement.")
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=25), follow_redirects=True,
                                 headers={"User-Agent": agent, "Accept": "text/html,application/xhtml+xml"}) as client:
        for ticker in ("JPM", "BAC"):
            row = cached_records(ticker).get((2025, 2))
            if not row:
                print(f"{ticker}: métadonnées Q2 2025 indisponibles")
                continue
            target = local_path(row)
            if target.exists():
                if not target.is_file() or target.is_symlink():
                    raise RuntimeError("Chemin de cache inattendu ; arrêt.")
                print(f"{ticker}: cache présent ; SHA-256 {sha256_file(target)}")
                continue
            try:
                status, size, digest = await download_one(client, row["url"], target)
                print(f"{ticker}: {status}, {size} octets, SHA-256 {digest}")
            except (httpx.HTTPError, RuntimeError, ValueError, OSError) as exc:
                print(f"{ticker}: arrêt de la collecte : {exc}")
                break


def load_progress(path: Path = PROGRESS) -> dict:
    if not path.exists():
        return {"version": 1, "documents": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("version") != 1 or not isinstance(value.get("documents"), dict):
        raise ValueError("Journal de collecte invalide ; arrêt sans téléchargement.")
    return value


def save_progress(progress: dict, path: Path = PROGRESS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(progress, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def validate_document(path: Path, record: dict) -> str:
    """Validate identity and period in the original iXBRL, without changing it."""
    from duomind_analyst.xbrl import load_store
    if not path.is_file() or path.is_symlink():
        raise ValueError("Fichier local absent ou lien symbolique.")
    digest = sha256_file(path)
    store = load_store(path, None)
    meta = store.meta
    expected_cik = BANKS[record["ticker"]]["cik"]
    if (meta.sha256 != digest or meta.doc_type != "10-Q" or meta.period_end != record["end"]
        or not meta.cik or not str(meta.cik).isdigit() or int(meta.cik) != expected_cik or not store.facts):
        raise ValueError("Identité, date, type 10-Q ou contenu iXBRL non confirmé.")
    return digest


async def collect(bank: str, limit: int) -> None:
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not agent or "@" not in agent or "example.com" in agent.lower():
        raise RuntimeError("SEC_USER_AGENT identifiable absent ; aucun téléchargement.")
    progress = load_progress()
    downloaded = 0
    banks = list(BANKS) if bank == "ALL" else [bank]
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=25), follow_redirects=True,
                                 headers={"User-Agent": agent, "Accept": "text/html,application/xhtml+xml"}) as client:
        for ticker in banks:
            records = cached_records(ticker)
            for year in range(2020, 2026):
                for quarter in (1, 2, 3):
                    row = records.get((year, quarter))
                    if row is None:
                        raise RuntimeError(f"{ticker} {year} Q{quarter} : métadonnées locales manquantes ; arrêt.")
                    key = f"{ticker}-{year}-Q{quarter}"
                    target = local_path(row)
                    previous = progress["documents"].get(key)
                    if previous and previous.get("status") == "validated":
                        if not target.is_file() or target.is_symlink() or sha256_file(target) != previous.get("sha256"):
                            raise RuntimeError(f"{key} : empreinte ou cache différent du journal ; arrêt.")
                        continue
                    if target.exists():
                        try:
                            digest = validate_document(target, row)
                        except (OSError, ValueError) as exc:
                            raise RuntimeError(f"{key} : fichier existant à examiner ; arrêt. {exc}") from exc
                        status = "cached_validated"
                    else:
                        if downloaded >= limit:
                            print(f"Lot terminé : {downloaded} nouveaux fichiers.", flush=True)
                            return
                        try:
                            _, size, digest = await download_one(client, row["url"], target)
                            downloaded += 1
                            if validate_document(target, row) != digest:
                                raise ValueError("Empreinte différente après téléchargement.")
                            status = "downloaded_validated"
                        except (httpx.HTTPError, RuntimeError, ValueError, OSError) as exc:
                            progress["documents"][key] = {**row, "status": "stopped_review_required",
                                "local_path": str(target), "error": str(exc), "updated_utc": datetime.now(timezone.utc).isoformat()}
                            save_progress(progress)
                            raise RuntimeError(f"{key} : collecte arrêtée : {exc}") from exc
                    progress["documents"][key] = {**row, "cik": BANKS[ticker]["cik"], "status": "validated",
                        "acquisition": status, "local_path": str(target), "sha256": digest,
                        "size_bytes": target.stat().st_size, "updated_utc": datetime.now(timezone.utc).isoformat()}
                    save_progress(progress)
                    print(f"{key} : {status}", flush=True)
    print(f"Collecte terminée : {downloaded} nouveaux fichiers.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true", help="Deux 10-Q maximum : JPM et BAC, Q2 2025")
    parser.add_argument("--inventory", action="store_true", help="Écrire la matrice des 144 périodes")
    parser.add_argument("--collect", action="store_true", help="Collecter un lot de 10-Q avec reprise et contrôle du cache")
    parser.add_argument("--bank", choices=("ALL", *BANKS), default="ALL")
    parser.add_argument("--limit", type=int, default=6, help="Nombre maximal de nouveaux documents par lot (1 à 18)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 18:
        parser.error("--limit doit être entre 1 et 18")
    if args.pilot:
        asyncio.run(pilot())
    if args.collect:
        asyncio.run(collect(args.bank, args.limit))
    if args.inventory:
        rows = inventory()
        path = ROOT.parent / "docs" / "inventaire_sec_2020_2025.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Inventaire : {path}")


if __name__ == "__main__":
    main()
