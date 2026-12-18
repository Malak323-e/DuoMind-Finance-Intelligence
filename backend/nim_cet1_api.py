"""DuoMind - API de consultation des indicateurs SEC NIM/CET1 (etape 46.8).

Route de lecture seule: GET /api/indicators/nim-cet1
Filtres facultatifs: bank=WFC|C, metric=NIM|CET1, year=2020..2025.

Cette route lit UNIQUEMENT les exports de preparation de l'etape 46.7.
Elle ne modifie ni les donnees existantes, ni le frontend, ni les fichiers SEC.
Les classifications sont des controles de coherence et NON des certifications.
"""

from __future__ import annotations

import csv
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path, PureWindowsPath
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/indicators", tags=["SEC NIM-CET1"])
DATA_DIR = Path(__file__).resolve().parent / "data"
STAGING_CSV = DATA_DIR / "duomind_nim_cet1_staging_2020_2025.csv"
PROVENANCE_CSV = DATA_DIR / "duomind_nim_cet1_provenance_check_2020_2025.csv"

STAGING_COLUMNS = {
    "bank", "year", "metric", "value_pct", "staging_class", "original_status",
    "source_filing_year", "source_table_id", "source_row_id", "source_file",
    "source_sha256", "comparison_pct", "comparison_filing_year",
    "comparison_table_id", "comparison_file", "comparison_sha256",
    "difference_pp", "selection_reason", "notes",
}
PROVENANCE_COLUMNS = {
    "bank", "year", "metric", "primary_sha_check", "comparison_sha_check",
    "staging_class",
}
EXPECTED_KEYS = {
    (bank, str(year), metric)
    for bank in ("WFC", "C")
    for year in range(2020, 2026)
    for metric in ("NIM", "CET1")
}
VALID_CLASSES = {
    "CROSS_CHECKED_TWO_FILINGS",
    "PROVISIONAL_ONE_FILING",
    "REVIEW_REQUIRED",
    "REVIEW_APPROACH_NOT_PROVEN",
    "REVIEW_UNKNOWN_STATUS",
    "BLOCKED_SOURCE_INTEGRITY",
}


def _read_csv(path: Path, required_columns: set[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"Export SEC absent: {path.name}. Relancer l'etape 46.7.",
        )
    try:
        with path.open("r", newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            missing = required_columns - set(reader.fieldnames or [])
            if missing:
                raise HTTPException(
                    status_code=503,
                    detail=f"Colonnes manquantes dans {path.name}: {sorted(missing)}",
                )
            return list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Lecture impossible pour {path.name}. Relancer l'etape 46.7.",
        ) from exc


def _number(value: str, *, field: str) -> float | None:
    if not value or not value.strip():
        return None
    try:
        number = Decimal(value.strip().replace(",", "."))
    except InvalidOperation as exc:
        raise HTTPException(status_code=503, detail=f"Valeur invalide dans {field}.") from exc
    if not number.is_finite():
        raise HTTPException(status_code=503, detail=f"Valeur non finie dans {field}.")
    if field in {"value_pct", "comparison_pct"} and not Decimal("0") <= number <= Decimal("100"):
        raise HTTPException(status_code=503, detail=f"Pourcentage hors plage dans {field}.")
    return float(number)


def _filename(local_path: str) -> str | None:
    """N'expose pas les chemins Windows locaux (nom de compte compris)."""
    if not local_path or not local_path.strip():
        return None
    return PureWindowsPath(local_path.strip().replace("/", "\\")).name


def _get_dataset() -> list[dict]:
    rows = _read_csv(STAGING_CSV, STAGING_COLUMNS)
    proofs = _read_csv(PROVENANCE_CSV, PROVENANCE_COLUMNS)

    staging_keys = [(r["bank"].strip(), r["year"].strip(), r["metric"].strip()) for r in rows]
    proof_keys = [(r["bank"].strip(), r["year"].strip(), r["metric"].strip()) for r in proofs]
    if (len(rows) != 24 or len(set(staging_keys)) != 24
            or set(staging_keys) != EXPECTED_KEYS
            or len(proofs) != 24 or len(set(proof_keys)) != 24
            or set(proof_keys) != EXPECTED_KEYS):
        raise HTTPException(
            status_code=503,
            detail="Exports incomplets ou dupliques. Relancer l'etape 46.7.",
        )

    proof_by_key = dict(zip(proof_keys, proofs))
    output = []
    for row in rows:
        key = (row["bank"].strip(), row["year"].strip(), row["metric"].strip())
        proof = proof_by_key[key]
        quality = row["staging_class"].strip()
        if quality not in VALID_CLASSES or quality != proof["staging_class"].strip():
            raise HTTPException(
                status_code=503,
                detail=f"Classification incoherente dans les exports pour {key}.",
            )
        value = _number(row["value_pct"], field="value_pct")
        if value is None:
            raise HTTPException(status_code=503, detail=f"Valeur absente pour {key}.")
        primary_ok = proof["primary_sha_check"].strip() == "HASH_OK"
        comparative_ok = proof["comparison_sha_check"].strip() in ("HASH_OK", "NOT_APPLICABLE")
        integrity_snapshot_ok = primary_ok and comparative_ok and quality != "BLOCKED_SOURCE_INTEGRITY"

        output.append({
            "bank": key[0],
            "year": int(key[1]),
            "metric": key[2],
            "value_pct": value,
            "value_unit": "%",
            "quality_class": quality,
            "original_status": row["original_status"].strip(),
            "review_required": quality != "CROSS_CHECKED_TWO_FILINGS",
            "integrity_snapshot_ok": integrity_snapshot_ok,
            "source": {
                "filing_year": int(row["source_filing_year"]),
                "document": _filename(row["source_file"]),
                "table_index": row["source_table_id"].strip(),
                "row_index": row["source_row_id"].strip(),
                "sha256": row["source_sha256"].strip(),
            },
            "comparison": {
                "filing_year": int(row["comparison_filing_year"])
                if row["comparison_filing_year"].strip() else None,
                "value_pct": _number(row["comparison_pct"], field="comparison_pct"),
                "document": _filename(row["comparison_file"]),
                "table_index": row["comparison_table_id"].strip() or None,
                "sha256": row["comparison_sha256"].strip() or None,
                "difference_pp": None,
                "comparability_note": "Écart bloqué : compatibilité des définitions et méthodologies non démontrée.",
            },
            "selection_reason": row["selection_reason"].strip(),
            "notes": row["notes"].strip(),
        })

    return sorted(output, key=lambda x: (x["bank"], x["year"], x["metric"]))


@router.get("/nim-cet1")
def get_nim_cet1(
    bank: Literal["WFC", "C"] | None = Query(default=None),
    year: int | None = Query(default=None, ge=2020, le=2025),
    metric: Literal["NIM", "CET1"] | None = Query(default=None),
):
    """Expose les donnees de preparation avec leurs reserves, sans les publier comme certifiees."""
    dataset = _get_dataset()
    filtered = [
        row for row in dataset
        if (bank is None or row["bank"] == bank)
        and (year is None or row["year"] == year)
        and (metric is None or row["metric"] == metric)
    ]
    return {
        "source": "DuoMind / audit SEC local - etape 46.7",
        "publication_state": "STAGING_READ_ONLY",
        "warning": (
            "Donnees de preparation, non certifiees. Les concordances sont entre "
            "publications d'une meme banque. Les empreintes SHA-256 sont issues "
            "du dernier controle 46.7, et non d'un nouveau controle en temps reel."
        ),
        "count": len(filtered),
        "quality_counts": dict(Counter(row["quality_class"] for row in filtered)),
        "items": filtered,
    }
