"""Replay the eight manual cases against the local Assistant HTTP endpoint."""
import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent.parent
CASES = (
    ("Quel est le résultat net de JPMorgan en 2025 ?", ["JPM"], 2025, ["net_income"], None),
    ("Et en 2024 ?", ["JPM"], 2024, ["net_income"], None),
    ("Et pour Bank of America en 2024, risque de marché ?", ["BAC"], 2024, [], "market risk"),
    ("Compare les deux banques en 2022 pour le risque de crédit.", ["JPM", "BAC"], 2022, [], "credit risk"),
    ("Compare la rentabilité de JPMorgan et Bank of America en 2025 et explique les principaux risques mentionnés dans leurs rapports.",
     ["JPM", "BAC"], 2025, ["net_income", "roe", "roa", "efficiency_ratio"], "risk factors"),
    ("Analyse le résultat net de Wells Fargo en 2024 et explique les facteurs qui influencent sa performance financière selon son rapport annuel.",
     ["WFC"], 2024, ["net_income"], "financial performance"),
    ("Compare le risque de crédit de JPMorgan et Bank of America en 2024.", ["JPM", "BAC"], 2024, [], "credit risk"),
    ("Compare les deux banques", [], None, [], None),
)


def check(result, case):
    _, banks, year, metrics, topic = case
    plan = result["plan"]
    if not banks:
        return {"clarification_without_tools": result["status"] == "clarification_needed" and not result["trace"]}
    synthesis = result["synthesis"]
    checked = {"scope": plan["banks"] == banks and plan["years"] == [year] and plan["metrics"] == metrics}
    source_records = {}
    for i, step in enumerate(result["results"], 1):
        for source in step["data"].get("sources", []):
            ref = f"R{i}-{step['arguments']['bank']}-{source['source_id']}"
            if ref in source_records:
                raise ValueError(f"Duplicate reference {ref}")
            source_records[ref] = source
    if topic:
        groups = synthesis["documentary"]
        checked["topic"] = plan["topics"] == [topic]
        checked["documentary_coverage"] = [g["bank"] for g in groups] == banks and all(g["excerpts"] for g in groups)
        checked["verbatim_scoped_excerpts"] = all(g["excerpts"] and all(
            (source := source_records.get(e["reference"])) is not None and source["bank"] == g["bank"]
            and source["year"] == year and e["quote"] in source["excerpt"] and bool(source["sha256"])
            for e in g["excerpts"]) for g in groups) and bool(groups)
    if metrics:
        checked["financial_evidence_available"] = all(any(row["metric"] == metric and any(
            v["status"] == "available" and v["references"] for v in row["values"]) for row in synthesis["financial"])
            for metric in metrics)
    if len(banks) == 2:
        checked["comparison"] = synthesis["comparison"] is True
    if topic == "financial performance":
        checked["wfc_complete_decimal_in_source"] = any("$19.7 billion" in s["excerpt"] for s in source_records.values())
        checked["wfc_no_truncated_decimal_in_answer"] = not any(e["quote"].rstrip().endswith("$19.")
            for group in synthesis["documentary"] for e in group["excerpts"])
    return checked


def save(path, rows):
    proof = path.with_suffix(".pending")
    proof.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    proof.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--mode", choices=("documentary", "auto", "both"), default="both")
    parser.add_argument("--check-only", action="store_true", help="Replay without overwriting the saved observations.")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/api/assistant/ask"
    proof = ROOT / "docs/rapport/preuve-regressions-assistant.json"
    export = ROOT / "frontend/public/evaluation-assistant-regressions.json"
    rows, full = [], []
    for mode in ("documentary", "auto") if args.mode == "both" else (args.mode,):
        context = None
        for number, case in enumerate(CASES, 1):
            question = case[0]
            payload = {"question": question, "context": context if number in (2, 3, 4) else None, "research_mode": mode}
            request = Request(url, json.dumps(payload).encode("utf-8"), {"Content-Type": "application/json"})
            with urlopen(request, timeout=200) as response:
                result = json.load(response)
            context = result.get("conversation_context", context)
            checks = check(result, case)
            trace = [*result["trace"], *(step for r in result["results"] for step in r["data"].get("agent_trace", []))]
            row = {"case": number, "question": question, "mode": mode, "status": result["status"], "ms": result["elapsed_ms"],
                   "checks": checks, "tool_calls": len(result["trace"]),
                   "model_calls": sum(s.get("agent") == "AnalystAgent" and s.get("attempt") is not None for s in trace),
                   "reflections": sum(s.get("agent") == "Reflection" for s in trace),
                   "fallbacks": sum(r["data"].get("status") == "extractive_fallback" for r in result["results"]), "trace": trace}
            rows.append(row)
            full.append({"case": number, "payload": payload, "response": result})
            if not args.check_only:
                save(proof, full)
                save(export, rows)
            print(f"{mode} case {number}: {row['status']} | {all(checks.values())=} | {row['model_calls']=} | {row['fallbacks']=}", flush=True)
    if not all(all(row["checks"].values()) for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
