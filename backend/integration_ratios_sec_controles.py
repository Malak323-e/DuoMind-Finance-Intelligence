"""Ajoute les ratios de la revue automatisée à l'API DuoMind, sous réserve.

Le pont ne sélectionne pas de nouveaux chiffres: il lit UNIQUEMENT le fichier
produit par verification_contextuelle_ratios_sec.py et revérifie l'intégrité des 10-K.
"""
from __future__ import annotations

import csv
import hashlib
import re
from functools import lru_cache
from pathlib import Path

FILE_NAME = "duomind_ratios_sources_controlees_2020_2025.csv"


@lru_cache(maxsize=128)
def _digest_on_disk(path_str: str, size: int, mtime_ns: int) -> str:
    h = hashlib.sha256()
    with open(path_str, "rb") as fh:
        for b in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def _safe_digest(path: Path):
    if not path.is_file():
        return None
    stat = path.stat()
    return _digest_on_disk(str(path), stat.st_size, stat.st_mtime_ns)


def add_scanned_rows(store, add, key_func, percent_func, catalogue: Path):
    """Injection non destructive: anciennes valeurs jamais remplacées."""
    datafile = catalogue.parent.parent / "data" / FILE_NAME
    if not datafile.is_file():
        return
    with datafile.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    required = {"bank", "year", "metric", "value_pct", "status", "source_document",
                "source_sha256", "source_table", "source_row", "reported_label",
                "methodology", "quality_note", "evidence_excerpt", "validation_rule"}
    if rows and not required.issubset(rows[0]):
        raise ValueError("Colonnes manquantes dans les données SEC revues automatiquement")
    for row in rows:
        key = key_func(row["bank"], row["year"], row["metric"])
        if key in store:
            raise ValueError(f"Doublon avec les séries existantes : {key}")
        if key[0] not in ("JPM", "BAC", "MS", "GS"):
            raise ValueError(f"Banque interdite dans la revue : {key}")
        if row["status"] != "AUTO_CONTEXT_CHECKED_REVIEW_PENDING":
            raise ValueError(f"Statut de revue inconnu pour {key}")
        doc = row["source_document"].strip()
        if (not re.fullmatch(r"[A-Z]{1,3}_20\d\d_\d{18}\.html", doc)
                or not doc.startswith(f"{key[0]}_{key[1]}_")):
            raise ValueError(f"Nom de document non conforme pour {key}")
        expected_sha = row["source_sha256"].lower().strip()
        if not re.fullmatch("[a-f0-9]{64}", expected_sha):
            raise ValueError(f"Empreinte SEC invalide pour {key}")
        if not row["validation_rule"].strip() or not row["evidence_excerpt"].strip():
            raise ValueError(f"Contexte manquant pour {key}")
        document_path = catalogue / doc
        ok = _safe_digest(document_path) == expected_sha
        actual = percent_func(row["value_pct"]) if ok else None
        status = row["status"] if ok else "BLOCKED_SOURCE_INTEGRITY"
        quality_note = row["quality_note"].strip() if ok else (
            "Le document SEC local ne correspond plus à la capture d'intégrité; "
            "cette valeur est masquée en attendant une nouvelle revue."
        )
        accession = row.get("filing_accession", "").strip()
        add(store, key, {
            "value_pct": actual,
            "status": status,
            "quality_note": quality_note,
            "review_required": True,
            "integrity_snapshot_ok": ok,
            "methodology": row["methodology"].strip() + "; règle: " + row["validation_rule"].strip(),
            "source": {
                "document": doc,
                "accession_number": accession or None,
                "filing_year": key[1],
                "table": row["source_table"].strip(),
                "row": row["source_row"].strip(),
                "sha256": expected_sha,
                "url": None,
            },
            "comparison": None,
        })
