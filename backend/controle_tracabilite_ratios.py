r"""DuoMind / Etape 46.7 : export de controle et tracabilite NIM/CET1.

A executer depuis backend :
    python .\controle_tracabilite_ratios.py

ENTREES (lecture seule) :
    data/duomind_nim_cet1_reconciliation_2020_2025.csv
    data/wfc_citi_nim_cet1_alignment_evidence_2020_2025.csv
    .cache/sec_filings_catalogue/... (documents SEC locaux existants)

SORTIES (nouvelles, sans ecraser les audits precedents) :
    data/duomind_nim_cet1_staging_2020_2025.csv
    data/duomind_nim_cet1_provenance_check_2020_2025.csv

L'etape 46.7 est un CONTROLE DE PREPARATION, pas une certification des ratios.
Elle ne change ni les routes FastAPI, ni le dashboard, ni les chiffres publies.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from filing_discovery import local_audit_path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
INPUT = DATA / "duomind_nim_cet1_reconciliation_2020_2025.csv"
EVIDENCE = DATA / "wfc_citi_nim_cet1_alignment_evidence_2020_2025.csv"
OUTPUT = DATA / "duomind_nim_cet1_staging_2020_2025.csv"
CHECKS = DATA / "duomind_nim_cet1_provenance_check_2020_2025.csv"

EXPECTED_KEYS = {
    (bank, str(year), metric)
    for bank in ("WFC", "C")
    for year in range(2020, 2026)
    for metric in ("NIM", "CET1")
}
REQUIRED = {
    "bank", "year", "metric", "value_pct", "status", "source_path",
    "source_sha256", "source_filing_year", "table_id", "row_id",
    "comparison_pct", "comparison_filing_year", "comparison_table_id",
    "comparison_source_path", "difference_pp", "selection_reason", "notes",
}
EVIDENCE_REQUIRED = {"bank", "filing_year", "source_file", "sha256"}


def read_rows(path: Path, required: set[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Fichier manquant : {path}")
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        columns = set(reader.fieldnames or [])
        missing = required - columns
        if missing:
            raise ValueError(f"{path.name} : colonnes manquantes : {sorted(missing)}")
        return list(reader)


def decimal_or_none(value: str) -> Decimal | None:
    if not value.strip():
        return None
    try:
        out = Decimal(value.strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(f"Pourcentage invalide : {value!r}") from exc
    if not out.is_finite() or not (Decimal("0") <= out <= Decimal("100")):
        raise ValueError(f"Pourcentage hors plage 0-100 : {value!r}")
    return out


def norm_path(path: str) -> str:
    return path.strip().replace("/", "\\").casefold()


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def verify_path(path_text: str, expected_hash: str, cache: dict) -> str:
    if not path_text.strip():
        return "MISSING_SOURCE_PATH"
    if len(expected_hash.strip()) != 64 or any(c not in "0123456789abcdefABCDEF" for c in expected_hash.strip()):
        return "MISSING_OR_BAD_SHA256"
    path = local_audit_path(path_text)
    if not path or not path.is_file():
        return "SOURCE_FILE_MISSING"
    key = str(path.resolve())
    if key not in cache:
        try:
            cache[key] = digest(path)
        except OSError:
            return "SOURCE_READ_ERROR"
    return "HASH_OK" if cache[key] == expected_hash.strip().lower() else "HASH_MISMATCH"


def build():
    rows = read_rows(INPUT, REQUIRED)
    source_rows = read_rows(EVIDENCE, EVIDENCE_REQUIRED)
    keys = [(r["bank"].strip(), r["year"].strip(), r["metric"].strip().upper()) for r in rows]
    if len(keys) != 24 or len(set(keys)) != 24 or set(keys) != EXPECTED_KEYS:
        raise ValueError("Les 24 couples (banque, annee, indicateur) doivent etre uniques et complets.")

    # Un document doit avoir un seul SHA256, meme s'il contient plusieurs lignes candidates.
    evidence_hashes: dict[tuple[str, str, str], str] = {}
    for r in source_rows:
        key = (r["bank"].strip(), r["filing_year"].strip(), norm_path(r["source_file"]))
        sha = r["sha256"].strip().lower()
        if key in evidence_hashes and evidence_hashes[key] != sha:
            raise ValueError(f"SHA256 contradictoires dans le CSV evidence : {key[:2]}")
        evidence_hashes[key] = sha

    hashed: dict[str, str] = {}
    staging, proofs = [], []
    for r in rows:
        bank, year, metric = r["bank"].strip(), r["year"].strip(), r["metric"].strip().upper()
        value = decimal_or_none(r["value_pct"])
        comparison = decimal_or_none(r["comparison_pct"])
        status = r["status"].strip()
        source_year = r["source_filing_year"].strip()
        next_year = r["comparison_filing_year"].strip()
        source_text, next_text = r["source_path"].strip(), r["comparison_source_path"].strip()
        if source_year != year:
            raise ValueError(f"Annee du rapport principal incorrecte : {bank} {year} {metric}")
        if value is None or not r["table_id"].strip() or not r["row_id"].strip():
            raise ValueError(f"Valeur ou ancrage SEC manquant : {bank} {year} {metric}")

        evidence_key = (bank, source_year, norm_path(source_text))
        reference_sha = evidence_hashes.get(evidence_key, "")
        source_sha = r["source_sha256"].strip().lower()
        if not reference_sha or reference_sha != source_sha:
            primary_check = "EVIDENCE_SHA_MISSING_OR_DIFFERENT"
        else:
            primary_check = verify_path(source_text, source_sha, hashed)

        if status == "SINGLE_FILING":
            if year != "2025" or next_text or comparison is not None:
                raise ValueError(f"SINGLE_FILING incoherent : {bank} {year} {metric}")
            comparison_check = "NOT_APPLICABLE"
        else:
            if next_year != str(int(year) + 1) or not next_text or comparison is None:
                raise ValueError(f"Comparatif manquant ou annee incorrecte : {bank} {year} {metric}")
            compare_sha = evidence_hashes.get((bank, next_year, norm_path(next_text)), "")
            comparison_check = (verify_path(next_text, compare_sha, hashed)
                                if compare_sha else "COMPARISON_SHA_NOT_IN_EVIDENCE")

        if status == "MATCHED_EXACT_TWO_FILINGS":
            if comparison is None or abs(value - comparison) > Decimal("0.005"):
                raise ValueError(f"Concordance non reproduite : {bank} {year} {metric}")
            # L'annee WFC 2020 CET1 est concordante, mais la source principale
            # est encore etiquetee APPROCHE_A_VERIFIER par l'etape 46.6.
            if "APPROCHE_A_VERIFIER" in r["selection_reason"].upper():
                review_class = "REVIEW_APPROACH_NOT_PROVEN"
            else:
                review_class = "CROSS_CHECKED_TWO_FILINGS"
        elif status == "SINGLE_FILING":
            review_class = "PROVISIONAL_ONE_FILING"
        elif status.startswith("REVIEW_"):
            review_class = "REVIEW_REQUIRED"
        else:
            review_class = "REVIEW_UNKNOWN_STATUS"

        if primary_check != "HASH_OK" or comparison_check not in ("HASH_OK", "NOT_APPLICABLE"):
            release_class = "BLOCKED_SOURCE_INTEGRITY"
        else:
            release_class = review_class

        # Staging = proposition de donnees et tracabilite uniquement.
        # Aucun chiffre n'est publie automatiquement par ce script.
        row = {
            "bank": bank, "year": year, "metric": metric, "value_pct": str(value),
            "unit": "percentage_points", "original_status": status,
            "staging_class": release_class, "dashboard_updated": "NO",
            "source_filing_year": source_year, "source_table_id": r["table_id"],
            "source_row_id": r["row_id"], "source_file": source_text,
            "source_sha256": source_sha,
            "comparison_pct": "" if comparison is None else str(comparison),
            "comparison_filing_year": next_year,
            "comparison_table_id": r["comparison_table_id"],
            "comparison_file": next_text,
            "comparison_sha256": "" if status == "SINGLE_FILING" else compare_sha,
            "difference_pp": r["difference_pp"],
            "selection_reason": r["selection_reason"], "notes": r["notes"],
        }
        staging.append(row)
        proofs.append({
            "bank": bank, "year": year, "metric": metric,
            "primary_sha_check": primary_check,
            "comparison_sha_check": comparison_check,
            "staging_class": release_class,
            "source_file": source_text, "comparison_file": next_text,
        })

    DATA.mkdir(parents=True, exist_ok=True)
    for path, batch in ((OUTPUT, staging), (CHECKS, proofs)):
        with path.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=list(batch[0].keys()), extrasaction="raise")
            writer.writeheader()
            writer.writerows(batch)

    print("\n=== DUOMIND / ETAPE 46.7 : TRACABILITE ===")
    print("24/24 indicateurs conserves : WFC et C, NIM et CET1, FY2020-FY2025")
    print("Classification :", dict(Counter(r["staging_class"] for r in staging)))
    print("Verification sources primaires :", dict(Counter(r["primary_sha_check"] for r in proofs)))
    print("Verification comparatifs :", dict(Counter(r["comparison_sha_check"] for r in proofs)))
    print(f"Export de preparation : {OUTPUT}")
    print(f"Preuves d'integrite : {CHECKS}")
    print("ATTENTION : aucune donnee n'a ete injectee dans l'API ou le dashboard.")


if __name__ == "__main__":
    build()
