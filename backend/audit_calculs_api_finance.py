"""DuoMind 47.2 - audit read-only des calculs de l'API financiere.

Controle les 6 banques pour une annee, ou 2020-2025 avec --all-years.
Ne modifie ni les routes, ni le frontend, ni les valeurs historiques.

Exemples (depuis backend, FastAPI demarre sur 8000):
    python audit_calculs_api_finance.py --year 2025
    python audit_calculs_api_finance.py --all-years

IMPORTANT: "OK_CALCUL" indique une coherence arithmetique, et NON
la validation independante d'un indicateur financier ou de sa source SEC.
"""

import argparse
import csv
import json
import math
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PAIRS = [("JPM", "BAC"), ("WFC", "C"), ("GS", "MS")]
BASE_METRICS = ("total_assets", "total_liabilities", "net_income")
ADVANCED_METRICS = ("roa", "roe", "nii")
METRICS = BASE_METRICS + ADVANCED_METRICS
FIELDS = [
    "bank", "year", "period", "metric", "status", "value",
    "unit", "method", "source", "note",
]


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def request_json(base_url, endpoint, params, timeout):
    url = f"{base_url.rstrip('/')}{endpoint}?{urlencode(params)}"
    try:
        req = Request(url, headers={"Accept": "application/json"})
        with urlopen(req, timeout=timeout) as response:
            return json.load(response), None
    except HTTPError as exc:
        detail = exc.reason
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
            detail = payload.get("detail", detail)
        except (ValueError, UnicodeError, AttributeError):
            pass
        return None, f"HTTP {exc.code}: {detail}"
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        return None, f"Connexion/API: {exc}"


def add(rows, bank, year, period, metric, status, value="", unit="", method="", source="", note=""):
    rows.append(dict(bank=bank, year=year, period=period, metric=metric,
                     status=status, value=value, unit=unit, method=method,
                     source=source, note=note))


def source_ref(value):
    if not isinstance(value, dict):
        return ""
    return str(value.get("accession_number") or value.get("source") or "")


def validate_advanced(bank, year, metric, item, rows):
    if not isinstance(item, dict):
        add(rows, bank, year, "ANNUAL", metric, "ABSENT_API", note="API avancee: valeur absente")
        return
    if metric == "nii":
        value = item.get("value_usd")
        billions = item.get("billions_usd")
        src = item.get("source") or {}
        issues = []
        if not numeric(value) or not numeric(billions):
            issues.append("Valeur NII non numerique")
        elif abs(value / 1e9 - billions) > 0.0011:
            issues.append("NII USD / milliards incoherents")
        if src.get("concept") != "InterestIncomeExpenseNet":
            issues.append("Concept XBRL inattendu")
        if src.get("period_start") != f"{year}-01-01" or src.get("period_end") != f"{year}-12-31":
            issues.append("Periode NII inattendue")
        if not source_ref(src):
            issues.append("Accession SEC absente")
        add(rows, bank, year, "ANNUAL", metric,
            "A_REVOIR" if issues else "COHERENT_CONCEPT_A_CONFIRMER",
            value if numeric(value) else "", "USD", item.get("method", ""),
            source_ref(src), "; ".join(issues) or "Concept NII a rapprocher du rapport annuel")
        return

    value = item.get("value_pct")
    numerator = item.get("numerator") or {}
    opening = item.get("opening_balance") or {}
    closing = item.get("closing_balance") or {}
    issues = []
    nums = [numerator.get("value"), opening.get("value"), closing.get("value")]
    if not all(numeric(v) for v in nums) or not numeric(value):
        issues.append("Entree ou ratio non numerique")
    else:
        avg = (nums[1] + nums[2]) / 2
        if avg <= 0 or abs(100 * nums[0] / avg - value) > 0.0011:
            issues.append("Ecart dans la formule du ratio")
    if numerator.get("period_start") != f"{year}-01-01" or numerator.get("period_end") != f"{year}-12-31":
        issues.append("Periode de resultat net incorrecte")
    if opening.get("period_end") != f"{year-1}-12-31":
        issues.append("Solde d'ouverture incorrect ou non disponible")
    if closing.get("period_end") != f"{year}-12-31":
        issues.append("Solde de cloture incorrect")
    if any(not source_ref(src) for src in (numerator, opening, closing)):
        issues.append("Accession SEC absente")
    source = " | ".join(source_ref(src) for src in (numerator, opening, closing))
    add(rows, bank, year, "ANNUAL", metric,
        "A_REVOIR" if issues else "OK_CALCUL_ESTIMATION",
        value if numeric(value) else "", "%", item.get("method", ""), source,
        "; ".join(issues) or "Ratio estime; peut differer du ratio officiel et du ROE common equity")


def expected_quarter_end(year, quarter):
    return date(year, (3, 6, 9, 12)[quarter-1], (31, 30, 30, 31)[quarter-1]).isoformat()


def expected_quarter_start(year, quarter):
    return date(year, (1, 4, 7, 10)[quarter-1], 1).isoformat()


def inspect_quarter(bank, year, quarter, metric, item, rows):
    period = f"Q{quarter}"
    if not isinstance(item, dict):
        add(rows, bank, year, period, metric, "ABSENT_API", note="Valeur trimestrielle absente")
        return None
    val = item.get("value")
    sources = item.get("sources") or []
    issues = []
    if not numeric(val):
        issues.append("Valeur trimestrielle non numerique")
    if item.get("period_end") != expected_quarter_end(year, quarter):
        issues.append("Date de fin inattendue")
    if metric == "net_income":
        if item.get("period_start") != expected_quarter_start(year, quarter):
            issues.append("Date de debut inattendue")
    elif item.get("period_start") is not None:
        issues.append("Solde instantane avec une date de debut")
    if not sources or any(not src.get("accession_number") for src in sources):
        issues.append("Preuve SEC manquante")
    method = item.get("method", "")
    if method.startswith("derived_") and len(sources) < 2:
        issues.append("Calcul derive sans deux sources")
    status = "A_REVOIR" if issues else ("OK_CALCUL_DERIVE_A_RECONCILIER" if method.startswith("derived_") else "API_PRESENTE_SOURCE_AUDITER")
    add(rows, bank, year, period, metric, status,
        val if numeric(val) else "", "USD", method,
        " | ".join(str(src.get("accession_number", "")) for src in sources),
        "; ".join(issues) or "Verification independante des valeurs SEC non realisee")
    return val if numeric(val) else None


def audit(years, base_url, timeout):
    rows = []
    for year in years:
        print(f"\nFY{year} :", flush=True)
        for bank_a, bank_b in PAIRS:
            params = {"bank_a": bank_a, "bank_b": bank_b, "year": year}
            annual, annual_error = request_json(base_url, "/api/finance/compare-banks", params, timeout)
            advanced, adv_error = request_json(base_url, "/api/finance/advanced", params, timeout)
            q_data = {}
            for quarter in range(1, 5):
                q_data[quarter] = request_json(base_url, "/api/finance/quarterly",
                                               {**params, "quarter": quarter}, timeout)
            print(f"  {bank_a}/{bank_b}: annual={annual_error or 'OK'}, advanced={adv_error or 'OK'}, "
                  f"quarters={' '.join(str(q)+('!' if q_data[q][1] else '+') for q in range(1, 5))}", flush=True)

            for bank, position in ((bank_a, "bank_a"), (bank_b, "bank_b")):
                annual_values = {}
                for metric in BASE_METRICS:
                    found = None
                    if annual and isinstance(annual.get("comparison"), list):
                        found = next((r for r in annual["comparison"] if r.get("metric") == metric), None)
                    if not found or found.get("status") != "available":
                        add(rows, bank, year, "ANNUAL", metric, "ABSENT_API",
                            note=annual_error or (found or {}).get("reason", "Non present dans la reponse annuelle"))
                    else:
                        item = found.get(position) or {}
                        val = item.get("value")
                        issues = []
                        if not numeric(val):
                            issues.append("Valeur non numerique")
                        if found.get("unit") != "USD":
                            issues.append("Unite annuelle inattendue")
                        if found.get("period_end") != f"{year}-12-31":
                            issues.append("Date de cloture annuelle inattendue")
                        if metric == "net_income" and found.get("period_start") != f"{year}-01-01":
                            issues.append("Periode annuelle du revenu inattendue")
                        if not item.get("source"):
                            issues.append("Numero SEC absent")
                        annual_values[metric] = val if numeric(val) else None
                        add(rows, bank, year, "ANNUAL", metric,
                            "A_REVOIR" if issues else "API_PRESENTE_SOURCE_AUDITER",
                            val if numeric(val) else "", found.get("unit", ""), "reported_us_gaap",
                            item.get("source", ""), "; ".join(issues) or "Verifier le concept XBRL dans sec_client.py")

                adv_metrics = (advanced or {}).get(position, {}).get("metrics", {})
                for metric in ADVANCED_METRICS:
                    validate_advanced(bank, year, metric, adv_metrics.get(metric), rows)
                    if adv_error and not adv_metrics:
                        rows[-1]["note"] = adv_error

                q_income = {}
                for quarter in range(1, 5):
                    qr, qerr = q_data[quarter]
                    for metric in BASE_METRICS:
                        matched = next((r for r in (qr or {}).get("comparison", []) if r.get("metric") == metric), None)
                        item = (matched or {}).get(position) if matched and matched.get("status") == "available" else None
                        value = inspect_quarter(bank, year, quarter, metric, item, rows)
                        if value is None and qerr:
                            rows[-1]["note"] = qerr
                        if metric == "net_income":
                            q_income[quarter] = value

                if all(numeric(q_income.get(q)) for q in range(1, 5)) and numeric(annual_values.get("net_income")):
                    total = sum(q_income[q] for q in range(1, 5))
                    diff = total - annual_values["net_income"]
                    add(rows, bank, year, "Q1_Q4_VS_FY", "net_income_reconciliation",
                        "A_REVOIR" if abs(diff) > 1_000_000 else "OK_CALCUL_RECONCILIE",
                        diff, "USD", "sum(Q1..Q4) - FY",
                        note="Ecart de reconciliation a investiguer; comparatifs/retraitements possibles" if abs(diff) > 1_000_000 else "Ecart <= 1 million USD (seuil de controle, pas validation SEC)")
                else:
                    add(rows, bank, year, "Q1_Q4_VS_FY", "net_income_reconciliation", "NON_TESTABLE",
                        note="Une ou plusieurs valeurs trimestrielles/annuelles manquent")
    return rows


def save(rows, years):
    DATA.mkdir(exist_ok=True)
    suffix = "2020_2025" if len(years) == 6 else str(years[0])
    csv_path = DATA / f"duomind_audit_calculs_api_{suffix}.csv"
    report_path = DATA / f"duomind_audit_calculs_api_{suffix}_resume.txt"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(row["status"] for row in rows)
    with report_path.open("w", encoding="utf-8") as handle:
        handle.write(f"DuoMind - Audit arithmetique API, FY {', '.join(map(str, years))}\n")
        handle.write("Ne certifie ni la justesse des sources SEC, ni la comparabilite bancaire.\n\n")
        for key, value in counts.most_common():
            handle.write(f"{key}: {value}\n")
        handle.write("\nAnomalies / absent:\n")
        for row in rows:
            if row["status"] in ("A_REVOIR", "ABSENT_API", "NON_TESTABLE"):
                handle.write(f"{row['bank']} {row['year']} {row['period']} {row['metric']} - "
                             f"{row['status']}: {row['note']}\n")
    print("\nBILAN :", dict(counts))
    print("DETAILS :", csv_path)
    print("RESUME  :", report_path)
    print("RAPPEL  : coherence API != certification des donnees SEC.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--year", type=int, default=2025)
    selection.add_argument("--all-years", action="store_true")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    years = list(range(2020, 2026)) if args.all_years else [args.year]
    if any(year not in range(2020, 2026) for year in years):
        parser.error("Annees autorisees : 2020 a 2025")
    rows = audit(years, args.base_url, args.timeout)
    save(rows, years)


if __name__ == "__main__":
    main()
