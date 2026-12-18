"""Mesure locale de Research ; ne modifie ni l'index ni les documents SEC.

Lancer depuis backend : python benchmark_research.py
Les résultats sont écrits sur la sortie standard, sans certification financière.
"""
import json
import time
from pathlib import Path

from duomind_research.grounded_pipeline import ResearchOrchestrator

CASES = (
    ("JPM", 2025, "What does JPMorgan say about credit risk in 2025?"),
    ("BAC", 2024, "What does Bank of America report about liquidity risk in 2024?"),
    ("GS", 2023, "What does Goldman Sachs report about market risk in 2023?"),
    ("WFC", 2022, "What does Wells Fargo report about credit risk in 2022?"),
    ("MS", 2021, "What does Morgan Stanley report about liquidity risk in 2021?"),
    ("JPM", 2025, "What was JPMorgan net interest income in 2025?"),
)


def main():
    orchestrator = ResearchOrchestrator(Path(__file__).parent / "data" / "duomind_sec_research.sqlite3")
    for bank, year, question in CASES:
        start = time.perf_counter()
        answer = orchestrator.answer(question, bank, year)
        elapsed = time.perf_counter() - start
        print(json.dumps({"bank": bank, "year": year, "question": question,
                          "seconds": round(elapsed, 2), "status": answer["status"],
                          "answer": answer["answer"], "verification": answer["verification"],
                          "agent_trace": answer["agent_trace"],
                          "sources": [{k: s.get(k) for k in ("source_id", "bank", "year", "document", "official_url")}
                                      for s in answer["sources"]]}), flush=True)


if __name__ == "__main__":
    main()
