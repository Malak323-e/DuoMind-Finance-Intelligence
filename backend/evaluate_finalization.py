"""Local pilot; never uses an LLM verdict as its own ground truth."""
import argparse
import asyncio
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from duomind_assistant import AssistantRequest, run
from duomind_research.router import DB, ResearchOrchestrator
from duomind_research.grounded_pipeline import StructuredOllamaClient

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "frontend/public/evaluation-pilot.json"
QUESTION = "What does JPMorgan report about credit risk in 2025?"
DOCUMENTARY_STRATEGIES = ("rag", "llm_only", "tools_once", "tools_reflection")


def documentary(strategy, question=QUESTION, bank="JPM", year=2025):
    if strategy not in DOCUMENTARY_STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    model = StructuredOllamaClient() if strategy != "rag" else None
    if strategy == "llm_only":
        response = httpx.post(model.base_url + "/api/chat", json={"model": model.model, "stream": False,
            "messages": [{"role": "user", "content": question}], "options": {"temperature": 0, "num_predict": 120}},
            timeout=90, trust_env=False)
        response.raise_for_status()
        return {"answer": response.json()["message"]["content"], "model": model.model, "status": "unverified",
                "tool_calls": 0, "model_calls": 1, "verified_citations": None, "corrected": None}
    result = ResearchOrchestrator(DB, model=model, attempts=1 if strategy == "tools_once" else 2).answer(
        question, bank, year, strategy != "rag")
    trace = result["agent_trace"]
    sources = {s["source_id"]: s for s in result["sources"]}
    refs = re.findall(r"\[SEC:([^\]]+)\]", result["answer"])
    checks = result["verification"]
    revised = any(t["agent"] == "Reflection" and t["status"] == "revised_request" for t in trace)
    return {"status": result["status"], "answer": result["answer"], "trace": trace,
            "model": model.model if model else None, "verification": checks,
            "bank_period_match": bool(sources) and all(s["bank"] == bank and s["year"] == year for s in sources.values()),
            "sources": list(sources.values()), "claims": result.get("claims", []),
            "citation_references": len(refs), "resolved_references": sum(r in sources for r in refs),
            "verified_citations": checks.get("passed"), "fallback": result["status"] == "extractive_fallback",
            "corrected": result["status"] == "generated_grounded_checks_passed" if revised else None, "tool_calls": 1,
            "model_calls": sum(t["agent"] == "AnalystAgent" and "attempt" in t for t in trace)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rows = []
    def record(case, strategy, fn):
        start = time.perf_counter()
        try:
            row = fn()
        except Exception as exc:
            row = {"status": "error", "error_type": type(exc).__name__}
        rows.append({"question": case, "strategy": strategy, "ms": round(1000*(time.perf_counter()-start)),
                     "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **row})
        temp = args.output.with_suffix(args.output.suffix + ".tmp")
        temp.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf8")
        temp.replace(args.output)
        print(strategy, row["status"], rows[-1]["ms"], flush=True)

    for q in ("Compare JPM et BAC en 2025", "Total assets JPM 2025", "Que dit le rapport ?",
              "Compare les actifs et les risques de JPM et BAC au Q2 2025", "Risque de crédit BAC Q4 2025"):
        def assistant():
            data = asyncio.run(run(AssistantRequest(question=q, research_mode="documentary")))
            evidence = [s for r in data["results"] for s in r["data"].get("evidence", [])]
            numeric = None
            if q == "Total assets JPM 2025":
                numeric = any(s["metric"] == "total_assets" and s["ticker"] == "JPM" and s["period"] == "FY2025"
                              and s["value"] == "4424900000000" and s["unit"] == "USD" for s in evidence)
            return {"status": data["status"], "plan": data["plan"], "trace": data["trace"],
                    "numeric_exact": numeric, "tool_calls": len(data["trace"])}
        record(q, "assistant_documentary", assistant)
    for strategy in DOCUMENTARY_STRATEGIES:
        record(QUESTION, strategy, lambda: documentary(strategy))


if __name__ == "__main__":
    main()
