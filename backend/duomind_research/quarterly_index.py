"""Additive 10-Q index in the existing Research database; never replaces 10-Ks."""
from __future__ import annotations

import re
from pathlib import Path
import sqlite3

from download_sec_filings import sha256_file
from quarterly_documents import load_progress, local_path
from .indexer import chunks, connection, read_connection, visible_text
from .risk_topics import literal_query


def setup(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS quarterly_filings (
          id INTEGER PRIMARY KEY, bank TEXT NOT NULL, year INTEGER NOT NULL, quarter INTEGER NOT NULL,
          basename TEXT NOT NULL, accession TEXT NOT NULL, source_url TEXT NOT NULL,
          file_sha256 TEXT NOT NULL, chunk_count INTEGER NOT NULL DEFAULT 0,
          UNIQUE(bank, year, quarter));
        CREATE TABLE IF NOT EXISTS quarterly_chunks (
          id INTEGER PRIMARY KEY, filing_id INTEGER NOT NULL REFERENCES quarterly_filings(id),
          ordinal INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(filing_id, ordinal));
        CREATE VIRTUAL TABLE IF NOT EXISTS quarterly_chunks_fts USING fts5(
          body, content='quarterly_chunks', content_rowid='id', tokenize='unicode61');
        CREATE TRIGGER IF NOT EXISTS quarterly_chunks_ai AFTER INSERT ON quarterly_chunks BEGIN
          INSERT INTO quarterly_chunks_fts(rowid, body) VALUES(new.id, new.body);
        END;
    """)


def index_document(db_path: Path, entry: dict) -> dict:
    path = local_path(entry)
    if entry.get("status") != "validated" or not path.is_file() or path.is_symlink():
        raise ValueError("Document trimestriel non validé ou absent.")
    digest = sha256_file(path)
    if digest != entry.get("sha256"):
        raise ValueError("Empreinte différente du journal : indexation refusée.")
    con = connection(db_path)
    try:
        setup(con)
        old = con.execute("SELECT file_sha256, chunk_count FROM quarterly_filings WHERE bank=? AND year=? AND quarter=?",
                          (entry["ticker"], entry["year"], entry["quarter"])).fetchone()
        if old:
            if old["file_sha256"] != digest:
                raise ValueError("Version du dépôt différente de l'index existant ; revue nécessaire.")
            return {"status": "cached", "chunks": old["chunk_count"]}
        text = visible_text(path.read_bytes())
        if not text.strip():
            raise ValueError("Aucun texte visible dans le document.")
        with con:
            cursor = con.execute("INSERT INTO quarterly_filings(bank,year,quarter,basename,accession,source_url,file_sha256) VALUES(?,?,?,?,?,?,?)",
                (entry["ticker"], entry["year"], entry["quarter"], path.name, entry["accession"], entry["url"], digest))
            filing_id = cursor.lastrowid
            count = 0
            for ordinal, fragment in chunks(text):
                con.execute("INSERT INTO quarterly_chunks(filing_id,ordinal,body) VALUES(?,?,?)", (filing_id, ordinal, fragment))
                count += 1
            con.execute("UPDATE quarterly_filings SET chunk_count=? WHERE id=?", (count, filing_id))
        return {"status": "indexed", "chunks": count}
    finally:
        con.close()


def search(db_path: Path, bank: str, year: int, quarter: int, query: str, risk: str | None = None, *,
           phrases: tuple[str, ...] = (), restrict_risk: bool = False) -> list[dict]:
    categories = {"credit": "credit risk", "market": "market risk", "liquidity": "liquidity risk", "operational": "operational risk"}
    if risk is not None and risk not in categories:
        raise ValueError("Catégorie de risque non prise en charge.")
    terms = (categories[risk],) if risk else phrases or tuple(dict.fromkeys(re.findall(r"[A-Za-z0-9]{3,}", query.lower())))[:12]
    expression = literal_query(terms)
    if not expression or not db_path.is_file():
        return []
    con = read_connection(db_path)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='quarterly_chunks_fts'").fetchone():
            return []
        rows = con.execute("""SELECT c.id, c.body, f.bank, f.year, f.quarter, f.basename,
                       f.accession, f.source_url, f.file_sha256
                FROM quarterly_chunks_fts JOIN quarterly_chunks c ON c.id=quarterly_chunks_fts.rowid
                JOIN quarterly_filings f ON f.id=c.filing_id
                WHERE quarterly_chunks_fts MATCH ? AND f.bank=? AND f.year=? AND f.quarter=?
                ORDER BY bm25(quarterly_chunks_fts) LIMIT 30""", (expression, bank, year, quarter)).fetchall()
        selected = []
        for row in rows:
            body = row["body"]
            positions = [body.casefold().find(term.casefold()) for term in terms] if risk or phrases else []
            anchors = [position for position in positions if position >= 0]
            if (risk or restrict_risk) and (not anchors or
                    len(re.findall(r"\brisk(?:\s+management)?\s+\d{1,3}(?:\s*[–-]\s*\d{1,3})?\b", body, re.I)) >= 3):
                continue
            anchor = min(anchors, default=0)
            start = max(0, anchor - 160)
            if phrases and start and not body[start - 1].isspace():
                boundary = re.search(r"\s+", body[start:anchor])
                if boundary:
                    start += boundary.end()
            selected.append((row, body[start:start + 850]))
            if len(selected) == 6:
                break
        return [{"bank": row["bank"], "year": row["year"], "quarter": row["quarter"], "doc_type": "10-Q",
                 "document": row["basename"], "accession_number": row["accession"], "official_url": row["source_url"],
                 "sha256": row["file_sha256"], "chunk_id": row["id"], "excerpt": excerpt,
                 "section": None} for row, excerpt in selected]
    finally:
        con.close()


def pending_documents() -> list[dict]:
    return [row for _, row in sorted(load_progress()["documents"].items()) if row.get("status") == "validated"]
