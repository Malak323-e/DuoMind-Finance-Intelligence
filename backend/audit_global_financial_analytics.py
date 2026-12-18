r"""DuoMind 47 - audit GLOBAL de pertinence et de couverture (lecture seule).

Périmètre : JPM, BAC, WFC, C, GS, MS ; FY2020–FY2025.
Ce script inventorie les données réellement disponibles, sans attribuer de
valeur fictive et sans modifier API, dashboard, SEC ni fichiers sources.

Depuis backend (PowerShell), FastAPI doit fonctionner sur 127.0.0.1:8000 :
    python .\audit_global_financial_analytics.py

Pour auditer aussi les trimestres, optionnellement :
    python .\audit_global_financial_analytics.py --quarterly

Ce n'est PAS une validation externe des chiffres affichés par l'API.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from filing_discovery import local_audit_path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BANKS = ("JPM", "BAC", "WFC", "C", "GS", "MS")
YEARS = range(2020, 2026)
PAIRS = (("JPM", "BAC"), ("WFC", "C"), ("GS", "MS"))
CORE = ("total_assets", "total_liabilities", "net_income")
ADVANCED = ("roa", "roe", "nii")
RATIOS = ("NIM", "CET1")

METRIC_PURPOSE = {
    "total_assets": ("P1", "Taille du bilan : contextualiser les autres indicateurs"),
    "total_liabilities": ("P2", "Structure du bilan / financement, sans conclure seul sur le risque"),
    "net_income": ("P1", "Rentabilité absolue et évolution historique"),
    "roa": ("P1", "Rentabilité rapportée aux actifs ; formule / périodes à auditer"),
    "roe": ("P1", "Rentabilité rapportée aux fonds propres ; formule / périodes à auditer"),
    "nii": ("P2", "Revenu net d'intérêts ; ne pas confondre avec NIM"),
    "NIM": ("P1", "Marge d'intermédiation ; vérifier la définition et la comparabilité"),
    "CET1": ("P1", "Solvabilité réglementaire : groupe consolidé / approche Standardized"),
}

COLUMNS = ["bank", "year", "period", "metric", "value", "unit", "status", "quality", "priority", "utility", "source", "notes"]


def read_csv(path: Path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def load_reference():
    """Lit les constantes Python par AST, sans importer ni exécuter le backend."""
    path = ROOT / "regulatory_metrics.py"
    out = {}
    if not path.is_file():
        return out
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "REGULATORY_DATA" for t in node.targets):
            values = ast.literal_eval(node.value)
            for bank, years in values.items():
                for year, metrics in years.items():
                    for metric, value in metrics.items():
                        out[(str(bank), int(year), metric.upper())] = value
    return out


def load_pilot():
    out = {}
    path = DATA / "duomind_nim_cet1_staging_2020_2025.csv"
    for r in read_csv(path):
        try:
            key = (r["bank"].strip(), int(r["year"]), r["metric"].strip().upper())
            if key in out:
                raise ValueError(f"Doublon pilote : {key}")
            out[key] = r
        except (ValueError, KeyError) as e:
            raise ValueError(f"Format du pilote invalide : {e}") from e
    return out


def source_catalog():
    audit = read_csv(DATA / "sec_document_quality_audit_2020_2025.csv")
    idx = {}
    folder = ROOT / ".cache" / "sec_filings_catalogue"
    for r in audit:
        try:
            key = (r.get("ticker", "").strip(), int(r.get("year", "")))
        except ValueError:
            continue
        raw = r.get("chosen_local_path", "").strip()
        path = local_audit_path(raw)
        if key[0] in BANKS and path and path.is_file():
            idx[key] = path.name
    for bank in BANKS:
        for year in YEARS:
            if (bank, year) in idx or not folder.is_dir():
                continue
            candidates = sorted(folder.glob(f"{bank}_{year}_*.html"))
            if not candidates:
                continue
            # Choix du document : 10-K principal, sauf WFC dont Exhibit 13 contient les ratios.
            exhibits = [p for p in candidates if "exhibit13" in p.name.lower()]
            regular = [p for p in candidates if "exhibit13" not in p.name.lower()]
            chosen = (exhibits or regular)[0] if bank == "WFC" else (regular or candidates)[0]
            idx[(bank, year)] = chosen.name
    return idx


def api_get(base: str, route: str, query: dict | None = None, timeout: int = 35):
    url = base.rstrip("/") + route
    if query:
        url += "?" + urlencode(query)
    try:
        with urlopen(url, timeout=timeout) as response:
            return json.load(response), ""
    except HTTPError as e:
        return None, f"HTTP_{e.code}"
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
        return None, type(e).__name__


def valid_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def blank_row(bank: str, year: int, period: str, metric: str, source: str = ""):
    priority, purpose = METRIC_PURPOSE[metric]
    return {"bank": bank, "year": year, "period": period, "metric": metric,
            "value": "", "unit": "", "status": "NON_TESTE", "quality": "",
            "priority": priority, "utility": purpose, "source": source, "notes": ""}


def annual_ratios(reference, pilot, docs):
    out = {}
    for bank in BANKS:
        for year in YEARS:
            for metric in RATIOS:
                row = blank_row(bank, year, "FY", metric, docs.get((bank, year), ""))
                key = (bank, year, metric)
                if key in reference:
                    row.update(value=reference[key], unit="%", status="PRESENT_REFERENCE_MANUELLE",
                               quality="METHODE_A_CONFIRMER", source="regulatory_metrics.py",
                               notes="Référence existante ; vérifier extraction/table/approche avant extension")
                elif key in pilot:
                    item = pilot[key]
                    status = item.get("staging_class", "INCONNU").strip()
                    row.update(value=item.get("value_pct", "").strip(), unit="%",
                               status="PRESENT_PILOTE", quality=status,
                               source=Path(item.get("source_file", "").replace("\\", "/")).name,
                               notes="Conserver les réserves ; ne jamais présenter comme certifié")
                elif metric == "NIM" and bank in ("GS", "MS"):
                    row.update(status="DEFINITION_A_ETUDIER",
                               notes="Chercher le yield NIM effectivement publié ; spread/margin ne sont pas automatiquement équivalents")
                else:
                    row.update(status=("SOURCE_LOCALE_A_EXAMINER" if row["source"] else "SOURCE_LOCALE_NON_REPEREE"),
                               notes="Valeur potentiellement publiée ; extraction et contrôles requis")
                out[(bank, year, metric)] = row
    return out


def read_comparison(raw, bank_a: str, bank_b: str, year: int, period: str, metrics=CORE):
    result = {}
    if not isinstance(raw, dict) or not isinstance(raw.get("comparison"), list):
        return result, "FORMAT_API_INATTENDU"
    returned_a = raw.get("bank_a", {})
    returned_b = raw.get("bank_b", {})
    tick_a = returned_a.get("ticker") if isinstance(returned_a, dict) else returned_a
    tick_b = returned_b.get("ticker") if isinstance(returned_b, dict) else returned_b
    if tick_a != bank_a or tick_b != bank_b:
        return result, "BANQUES_INCOHERENTES"
    for item in raw["comparison"]:
        metric = item.get("metric") if isinstance(item, dict) else None
        if metric not in metrics:
            continue
        if item.get("status") != "available":
            for bank in (bank_a, bank_b):
                result[(bank, year, period, metric)] = ("ABSENT_API", "", "", item.get("reason", "Non disponible"))
            continue
        for bank, side in ((bank_a, "bank_a"), (bank_b, "bank_b")):
            fact = item.get(side)
            if not isinstance(fact, dict):
                result[(bank, year, period, metric)] = ("REPONSE_INVALIDE", "", "", "Objet de valeur absent")
                continue
            value = fact.get("billions")
            if not valid_num(value):
                result[(bank, year, period, metric)] = ("VALEUR_INVALIDE", "", "", "Montant non numérique")
                continue
            sources = fact.get("sources") or []
            accessions = [str(s.get("accession_number", "")) for s in sources if isinstance(s, dict)]
            if not accessions and fact.get("source"):
                accessions = [str(fact["source"])]
            quality = "SOURCE_A_VERIFIER" if accessions else "REFERENCE_ABSENTE"
            note = ("Méthode=" + str(fact.get("method", "reported"))) if period != "FY" else ""
            result[(bank, year, period, metric)] = ("DISPONIBLE_API", value, "; ".join(accessions), note + "; " + quality)
    return result, ""


def live_core(base: str, quarterly: bool):
    values = {}
    errors = []
    patterns = [("FY", "/api/finance/compare-banks", None)]
    if quarterly:
        patterns += [(f"Q{q}", "/api/finance/quarterly", q) for q in (1, 2, 3, 4)]
    for year in YEARS:
        for period, endpoint, q in patterns:
            for a, b in PAIRS:
                params = {"bank_a": a, "bank_b": b, "year": year}
                if q is not None:
                    params["quarter"] = q
                raw, err = api_get(base, endpoint, params)
                if err:
                    errors.append(f"{period} {year} {a}/{b}: {err}")
                    for bank in (a, b):
                        for metric in CORE:
                            values[(bank, year, period, metric)] = ("API_ERREUR", "", "", err)
                    continue
                partial, problem = read_comparison(raw, a, b, year, period)
                if problem:
                    errors.append(f"{period} {year} {a}/{b}: {problem}")
                values.update(partial)
                for bank in (a, b):
                    for metric in CORE:
                        key = (bank, year, period, metric)
                        if key not in values:
                            values[key] = ("METRIQUE_ABSENTE_REPONSE", "", "", problem or "Champ absent")
            print(f"[API] {period} {year} : 6 banques examinées", flush=True)
    return values, errors


def write_csv(name, rows):
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / name
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path


def main():
    cli = argparse.ArgumentParser(description="Audit global DuoMind, sans modification du projet")
    cli.add_argument("--quarterly", action="store_true", help="Audite aussi 4 trimestres / an dans l'API locale")
    cli.add_argument("--no-api", action="store_true", help="Inventaire local seulement, sans appel au backend")
    cli.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = cli.parse_args()

    refs = load_reference()
    pilot = load_pilot()
    docs = source_catalog()
    problems = []
    if len(pilot) != 24:
        problems.append(f"Pilote : {len(pilot)} lignes (24 attendues)")
    if len(docs) != 36:
        problems.append(f"Rapports SEC locaux repérés : {len(docs)} / 36")
    duplicates = set(refs) & set(pilot)
    if duplicates:
        raise ValueError(f"Doublons pilote/référentiel : {sorted(duplicates)}")
    ratios = annual_ratios(refs, pilot, docs)
    vals, errors = ({}, []) if args.no_api else live_core(args.api_url, args.quarterly)

    annual = []
    for bank in BANKS:
        for year in YEARS:
            for m in (*CORE, *ADVANCED, *RATIOS):
                if m in RATIOS:
                    annual.append(ratios[(bank, year, m)])
                    continue
                row = blank_row(bank, year, "FY", m, docs.get((bank, year), ""))
                if m in ADVANCED:
                    row.update(status="API_AVANCEE_A_AUDITER", notes="ROA/ROE/NII visibles dans le dashboard ; vérifier l'API avancée et les formules")
                elif args.no_api:
                    row.update(status="API_NON_TESTEE", notes="Ne signifie PAS que le chiffre manque")
                else:
                    status, value, src, note = vals.get((bank, year, "FY", m), ("API_NON_REPONDUE", "", "", ""))
                    row.update(status=status, value=value, unit="Md$" if value != "" else "", source=src or row["source"], notes=note)
                annual.append(row)

    quarterly = []
    if args.quarterly:
        for bank in BANKS:
            for year in YEARS:
                for q in (1, 2, 3, 4):
                    period = f"Q{q}"
                    for m in CORE:
                        row = blank_row(bank, year, period, m, docs.get((bank, year), ""))
                        status, value, src, note = vals.get((bank, year, period, m), ("API_NON_REPONDUE", "", "", ""))
                        row.update(status=status, value=value, unit="Md$" if value != "" else "", source=src or row["source"], notes=note)
                        quarterly.append(row)

    annual_path = write_csv("duomind_audit_global_annuel_2020_2025.csv", annual)
    quarterly_path = write_csv("duomind_audit_global_trimestriel_2020_2025.csv", quarterly) if quarterly else None
    annual_counter = Counter(row["status"] for row in annual)
    report = DATA / "duomind_audit_global_synthese.txt"
    lines = [
        "DUOMIND — ETAPE 47 / AUDIT GLOBAL — FY2020-FY2025",
        "6 banques : JPM, BAC, WFC, C, GS, MS",
        f"Cas annuels examines : {len(annual)} (8 indicateurs x 6 banques x 6 ans)",
        f"Cas trimestriels examines : {len(quarterly)} (3 indicateurs x 6 banques x 6 ans x 4 trimestres)",
        f"Rapports SEC locaux reperes : {len(docs)}/36",
        f"NIM/CET1 existants (reference manuelle) : {len(refs)}",
        f"NIM/CET1 existants (pilote avec reserves) : {len(pilot)}",
        "",
        "ETATS ANNUELS (ne pas confondre NON TESTE et ABSENT) :",
        *[f"  {state}: {count}" for state, count in sorted(annual_counter.items())],
        "",
        "LIMITES :",
        "- Les indicateurs avances ROA/ROE/NII necessitent une analyse de l'API et de leurs formules.",
        "- La presence d'un chiffre dans l'API ne certifie ni sa source ni sa definition.",
        "- NIM GS/MS : ne pas remplacer un margin par un spread ou une marge pre-tax.",
        "- CET1 : groupe consolide et approche Standardized; exclure minimums/regulatory requirements.",
        "- Ne pas presenter les donnees pilotes comme verifiees en audit independant.",
        "- Les fichiers sources restent inchanges.",
        "",
        "ANOMALIES / CONTROLES A POURSUIVRE :",
        *(problems or ["Aucune anomalie de volume local detectee"]),
        *(errors[:40] or ["Aucune erreur d'appel HTTP detectee (ou API non testee)"]),
    ]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n=== DUOMIND / AUDIT GLOBAL 47 ===")
    for line in lines[:12]:
        print(line)
    print("\nFichiers generes :")
    print("-", annual_path.name)
    if quarterly_path:
        print("-", quarterly_path.name)
    print("-", report.name)
    print("\nAucun chiffre manquant n'a ete invente. Aucune API ni source existante modifiee.")


if __name__ == "__main__":
    main()
