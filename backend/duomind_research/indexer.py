"""Local, read-only SEC 10-K/EX-13 index. No financial facts are calculated here."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup

BANKS = ("JPM", "BAC", "WFC", "C", "GS", "MS")
YEARS = range(2020, 2026)
MAX_FILE_BYTES = 50 * 1024 * 1024
CHUNK_SIZE = 1700
OVERLAP = 180


@dataclass(frozen=True)
class Filing:
    bank: str
    year: int
    path: Path
    accession: str | None
    source_url: str | None
    doc_type: str


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_connection(db_path: Path) -> sqlite3.Connection:
    from corpus_mode import frozen
    immutable = frozen() and db_path.resolve() == Path(__file__).resolve().parents[1]/"data/duomind_sec_research.sqlite3"
    wal = Path(str(db_path) + "-wal")
    if immutable and wal.exists() and wal.stat().st_size:
        raise sqlite3.OperationalError("Uncheckpointed corpus")
    con = sqlite3.connect(db_path.resolve().as_uri() + ("?mode=ro&immutable=1" if immutable else "?mode=ro"), uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS filings (
            id INTEGER PRIMARY KEY, bank TEXT NOT NULL, year INTEGER NOT NULL,
            basename TEXT NOT NULL, file_sha256 TEXT NOT NULL,
            accession TEXT, source_url TEXT, doc_type TEXT NOT NULL,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(bank, year)
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY, filing_id INTEGER NOT NULL REFERENCES filings(id),
            ordinal INTEGER NOT NULL, body TEXT NOT NULL,
            UNIQUE(filing_id, ordinal)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            body, content='chunks', content_rowid='id', tokenize='unicode61'
        );
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
          INSERT INTO chunks_fts(rowid, body) VALUES(new.id, new.body);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
          INSERT INTO chunks_fts(chunks_fts, rowid, body)
          VALUES('delete', old.id, old.body);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
          INSERT INTO chunks_fts(chunks_fts, rowid, body)
          VALUES('delete', old.id, old.body);
          INSERT INTO chunks_fts(rowid, body) VALUES(new.id, new.body);
        END;
    """)
    return con


def _catalogue(root: Path) -> dict[tuple[str, int], dict]:
    file = root / "data" / "filings_all_2020_2025.json"
    if not file.is_file():
        return {}
    rows = json.loads(file.read_text(encoding="utf-8-sig")).get("filings", [])
    result = {}
    for row in rows:
        try:
            key = (str(row["ticker"]), int(row["fiscal_year"]))
        except (KeyError, TypeError, ValueError):
            continue
        if key[0] in BANKS and key[1] in YEARS and row.get("status") == "found":
            result[key] = row
    return result


def _audit_selection(root: Path) -> dict[tuple[str, int], str]:
    audit = root / "data" / "sec_document_quality_audit_2020_2025.csv"
    if not audit.is_file():
        return {}
    out = {}
    with audit.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                key = (row.get("ticker", ""), int(row.get("year", "")))
            except ValueError:
                continue
            if key[0] in BANKS and key[1] in YEARS:
                # Cross-machine safe: old audit paths may be Windows paths.
                basename = row.get("chosen_local_path", "").replace("\\", "/").rsplit("/", 1)[-1]
                if re.fullmatch(r"[A-Z]{1,3}_20\d\d_(?:\d{18}|exhibit13)\.html", basename):
                    out[key] = basename
    return out


def _wfc_exhibit_urls(root: Path) -> dict[int, str]:
    path = root / "data" / "wfc_exhibit13_audit_2020_2024.csv"
    if not path.is_file():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                year = int(r["year"])
            except (KeyError, ValueError):
                continue
            url = r.get("exhibit_url", "")
            if r.get("status") in ("downloaded", "cached") and url.startswith("https://www.sec.gov/Archives/"):
                out[year] = url
    return out


def discover(root: Path, bank: str | None = None, year: int | None = None) -> list[Filing]:
    if bank is not None and bank not in BANKS:
        raise ValueError(f"Banque incorrecte : {bank}")
    if year is not None and year not in YEARS:
        raise ValueError(f"Année hors périmètre : {year}")
    folder = root / ".cache" / "sec_filings_catalogue"
    if not folder.is_dir():
        raise FileNotFoundError(f"Cache SEC local absent : {folder}")
    metadata = _catalogue(root)
    choices = _audit_selection(root)
    extra_urls = _wfc_exhibit_urls(root)
    results = []
    for ticker in ((bank,) if bank else BANKS):
        for fy in ((year,) if year else YEARS):
            key = (ticker, fy)
            possible = sorted(folder.glob(f"{ticker}_{fy}_*.html"))
            possible = [p for p in possible if p.is_file() and not p.is_symlink()]
            if not possible:
                continue
            preferred = choices.get(key)
            # Prefer EX-13 for WFC; primary 10-K may incorporate the financials by reference.
            if preferred:
                selected = next((p for p in possible if p.name == preferred), None)
            else:
                selected = None
            if selected is None:
                exhibit = [p for p in possible if "exhibit13" in p.name.lower()]
                normal = [p for p in possible if "exhibit13" not in p.name.lower()]
                selected = (exhibit or normal)[0] if ticker == "WFC" else (normal or possible)[0]
            record = metadata.get(key, {})
            is_exhibit = "exhibit13" in selected.name.lower()
            url = extra_urls.get(fy) if is_exhibit else record.get("document_url")
            if is_exhibit and not url:
                from .provenance import verified_url
                url = verified_url(root, ticker, fy, record.get("accession_number"), selected.name,
                                   hashlib.sha256(selected.read_bytes()).hexdigest())
            if not isinstance(url, str) or not url.startswith("https://www.sec.gov/Archives/"):
                url = None
            results.append(Filing(ticker, fy, selected, record.get("accession_number"), url,
                                  "EX-13" if is_exhibit else "10-K"))
    return results


def visible_text(raw: bytes) -> str:
    soup = BeautifulSoup(raw, "lxml")
    for tag in soup.find_all(["script", "style", "noscript", "svg", "ix:header"]):
        tag.decompose()
    # SEC ix:nonNumeric displayed text must remain: it is part of the filing.
    rawtext = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", rawtext).strip()


def chunks(text: str):
    """Overlap preserves context across adjacent excerpts."""
    cursor, ordinal = 0, 0
    while cursor < len(text):
        boundary = min(cursor + CHUNK_SIZE, len(text))
        if boundary < len(text):
            near_space = text.rfind(" ", max(cursor + CHUNK_SIZE // 2, boundary - 180), boundary)
            if near_space > cursor:
                boundary = near_space
        fragment = text[cursor:boundary].strip()
        if fragment:
            yield ordinal, fragment
            ordinal += 1
        if boundary == len(text):
            break
        cursor = max(cursor + 1, boundary - OVERLAP)


def index_one(con: sqlite3.Connection, filing: Filing) -> dict:
    if filing.path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"SEC >50 Mo : {filing.path.name} (aucune troncature implicite)")
    digest = sha256(filing.path)
    old = con.execute("SELECT id, file_sha256, chunk_count FROM filings WHERE bank=? AND year=?",
                      (filing.bank, filing.year)).fetchone()
    if old and old["file_sha256"] == digest and old["chunk_count"] > 0:
        return {"bank": filing.bank, "year": filing.year, "status": "unchanged",
                "chunks": old["chunk_count"], "document": filing.path.name}
    text = visible_text(filing.path.read_bytes())
    if len(text) < 300:
        raise ValueError(f"Texte SEC insuffisant : {filing.path.name}")
    with con:
        if old:
            con.execute("DELETE FROM chunks WHERE filing_id=?", (old["id"],))
            con.execute("DELETE FROM filings WHERE id=?", (old["id"],))
        cur = con.execute("""INSERT INTO filings
          (bank,year,basename,file_sha256,accession,source_url,doc_type,chunk_count)
          VALUES (?,?,?,?,?,?,?,0)""",
          (filing.bank, filing.year, filing.path.name, digest, filing.accession,
           filing.source_url, filing.doc_type))
        doc_id, count = cur.lastrowid, 0
        batch = []
        for i, body in chunks(text):
            batch.append((doc_id, i, body))
            if len(batch) == 200:
                con.executemany("INSERT INTO chunks(filing_id,ordinal,body) VALUES (?,?,?)", batch)
                count += len(batch)
                batch.clear()
        if batch:
            con.executemany("INSERT INTO chunks(filing_id,ordinal,body) VALUES (?,?,?)", batch)
            count += len(batch)
        con.execute("UPDATE filings SET chunk_count=? WHERE id=?", (count, doc_id))
    return {"bank": filing.bank, "year": filing.year, "status": "indexed",
            "chunks": count, "document": filing.path.name}


def index_all(root: Path, db_path: Path, bank: str | None = None, year: int | None = None) -> list[dict]:
    documents = discover(root, bank, year)
    if not documents:
        raise FileNotFoundError("Aucun rapport SEC local pour ce filtre. Cache existant requis.")
    con = connection(db_path)
    try:
        return [index_one(con, doc) for doc in documents]
    finally:
        con.close()


def status(db_path: Path) -> dict:
    if not db_path.is_file():
        return {"ready": False, "documents": 0, "chunks": 0, "detail": "Index absent : lancer l'indexation."}
    con = read_connection(db_path)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='filings'").fetchone():
            return {"ready": False, "documents": 0, "chunks": 0, "detail": "Index annuel absent."}
        count = con.execute("SELECT COUNT(*) FROM filings").fetchone()[0]
        total = con.execute("SELECT COALESCE(SUM(chunk_count),0) FROM filings").fetchone()[0]
        return {"ready": count > 0, "documents": count, "chunks": total}
    finally:
        con.close()


def corpus_status(db_path: Path) -> dict:
    """Read actual index counts and indexed bank/period combinations for the UI."""
    corpus: dict = {"annual": [], "quarterly": []}
    if db_path.is_file():
        con = read_connection(db_path)
        try:
            schema = {row[0] for row in con.execute("SELECT name FROM sqlite_master")}
            if {"filings", "chunks_fts"} <= schema:
                corpus["annual"] = [dict(row) for row in con.execute(
                    "SELECT bank, year, doc_type, chunk_count FROM filings WHERE chunk_count > 0 ORDER BY bank, year")]
            if {"quarterly_filings", "quarterly_chunks_fts"} <= schema:
                corpus["quarterly"] = [dict(row) for row in con.execute(
                    "SELECT bank, year, quarter, chunk_count FROM quarterly_filings WHERE chunk_count > 0 ORDER BY bank, year, quarter")]
        finally:
            con.close()
    return {"ready": any(corpus.values()), "corpus": corpus}
