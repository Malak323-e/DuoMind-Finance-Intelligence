"""Exercise the running stage 52 API. Reference checks read the unchanged SEC filings."""
import argparse
import json
from decimal import Decimal
from pathlib import Path
from time import perf_counter

import httpx
from benchmark_delivery import reference

QUESTION = "Compare les performances financières de JPMorgan Chase et Bank of America entre 2023 et 2025. Analyse leur rentabilité, leur évolution et leur efficacité opérationnelle en citant les sources SEC."
RETURNS = ["net_income", "roe", "roa", "efficiency_ratio"]
CASES = [
    ("demande_signalee", QUESTION, "fr", "auto", "quantitative", RETURNS),
    ("simple", "Total assets of JPM in 2025", "en", "auto", "quantitative", ["total_assets"]),
    ("suivi", "Et en 2023 ?", "fr", "documentary", "quantitative", ["total_assets"]),
    ("trois_banques", "Compare total assets of GS, MS and BAC in 2024", "en", "documentary", "quantitative", ["total_assets"]),
    ("historique_inedit", "How did profitability and net interest income evolve at Wells Fargo from 2023 to 2025?", "en", "documentary", "quantitative", RETURNS + ["net_interest_income"]),
    ("mixte", "Analyse le total des actifs et le risque de crédit de JPM en 2025 avec des passages SEC.", "fr", "documentary", "mixed", ["total_assets"]),
    ("ambiguite", "Que dit le rapport ?", "fr", "auto", "clarification", []),
    ("indisponible", "Quelle est la NIM de Goldman Sachs en 2024 ?", "fr", "auto", "quantitative", ["nim"]),
    ("trimestre", "What was BAC net income in Q2 2025?", "en", "auto", "quantitative", ["net_income"]),
    ("facteurs", "Pourquoi le résultat net de Wells Fargo a-t-il évolué en 2024 ?", "fr", "agentic", "mixed", ["net_income"]),
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    previous = None
    for name, question, lang, mode, intent, metrics in CASES:
        body = dict(question=question, language=lang, research_mode=mode)
        if name == "suivi":
            body["context"] = previous
        started = perf_counter()
        response = httpx.post(args.api + "/api/assistant/ask", json=body, timeout=180)
        response.raise_for_status()
        result = response.json()
        if name == "simple":
            previous = result.get("conversation_context")
        plan = result["plan"]
        actual = "clarification" if plan["clarification"] else plan["intent"]
        summary = result.get("synthesis", {})
        row = dict(case=name, question=question, language=lang, mode=mode, intent_expected=intent,
                   intent=actual, intent_ok=actual == intent, metrics_expected=metrics, metrics=plan.get("metrics", []),
                   metrics_covered=len(set(metrics) & set(plan.get("metrics", []))), banks=plan.get("banks"),
                   years=plan.get("years"), status=result["status"], latency_ms=round((perf_counter()-started)*1000),
                   tools=result["trace"], briefing=summary.get("briefing"), narrative=summary.get("narrative", {}).get(lang, []),
                   numeric_checks=[], documents=[], available_cells=0, sourced_cells=0, missing_cells=0)
        for item in result["results"]:
            data = item["data"]
            if item["tool"] == "analyst":
                refs = {r["id"]:r for r in data.get("evidence", [])}
                for block in data.get("results", []):
                    for cell in block["cells"]:
                        if cell["status"] != "ok":
                            row["missing_cells"] += 1
                            continue
                        row["available_cells"] += 1
                        row["sourced_cells"] += int(bool(cell["evidence"]) and all(k in refs and refs[k]["ticker"] == cell["ticker"] for k in cell["evidence"]))
                        if block["metric"] in {"total_assets", "total_liabilities"} and cell["period"].startswith("FY"):
                            ref = reference(cell["ticker"], int(cell["period"][2:]), block["metric"])
                            row["numeric_checks"].append(dict(reference=ref["usd"], actual=cell["value"], accession_file=ref["document"],
                                                           matches=Decimal(str(cell["value"])) == Decimal(ref["usd"])))
            else:
                excerpts = [e for d in summary.get("documentary", []) if d["bank"] == item["arguments"]["bank"] for e in d["excerpts"]]
                row["documents"].append(dict(status=data.get("status"), trace=data.get("agent_trace"), verification=data.get("verification"),
                    quotes=[dict(quote=e["quote"], reference=e["reference"], url=e["url"], verbatim=any(
                        e["quote"] in s["excerpt"] and s["official_url"] == e["url"] for s in data.get("sources", []))) for e in excerpts]))
        rows.append(row)
        args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(name, row["status"], row["metrics_covered"], "/", len(metrics), row["latency_ms"], flush=True)

if __name__ == "__main__":
    main()
