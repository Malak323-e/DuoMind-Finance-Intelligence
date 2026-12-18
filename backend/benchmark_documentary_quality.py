"""Compare saved Assistant responses with a sequential replay on the local API."""
import argparse
import json
from statistics import mean, median
import re
from urllib.request import Request, urlopen

from benchmark_assistant_regressions import CASES, ROOT, save
from duomind_research.risk_topics import risk_phrases


HOLDOUT = (
    ("Comment Goldman Sachs décrit-il la gestion du risque de liquidité en 2024 ?", ["GS"], 2024, "liquidity risk"),
    ("What does Citigroup say about operational risk in its 2023 annual report?", ["C"], 2023, "operational risk"),
    ("Pourquoi le résultat net de Morgan Stanley a-t-il changé en 2024 selon son rapport annuel ?", ["MS"], 2024, "financial performance"),
)
REJECTION_STAGES = {"VerificationAgent", "CitationDisplayGuard", "CitationSelector", "CitationCoverageGuard"}


def substantive(quote, topic):
    """Explainable topical relevance proxy; it does not replace reading the excerpts."""
    plain = quote.casefold()
    if topic == "financial performance":
        return bool("net income" in plain and re.search(r"due to|driven by|reflect(?:s|ing|ed)|attributable to|offset by", plain))
    terms = risk_phrases(topic)
    if not any(term in plain for term in terms):
        return False
    if re.search(r"\b(?:see|refer to)\b.*\b(?:page \d|section|item \d)|\brisk is (?:the risk|composed of|defined as)\b", plain):
        return False
    return bool(re.search(r"\b(?:expos\w*|hedg\w*|monit\w*|limit\w*|loss\w*|lend\w*|liabilit\w*|"
                          r"derivativ\w*|control\w*|assess\w*|stress\w*|funding|sensitiv\w*|manag\w*|mitigat\w*)\b", plain))


def observe(result, banks, year, topic):
    data = result.get("synthesis", {})
    docs = data.get("documentary", [])
    quotes = [q["quote"] for d in docs for q in d["excerpts"]]
    sources, rejections, verdicts = {}, [], []
    for index, tool in enumerate(result["results"], 1):
        if tool["tool"] == "analyst":
            continue
        bank, details = tool["arguments"]["bank"], tool["data"]
        for source in details.get("sources", []):
            sources[f"R{index}-{bank}-{source['source_id']}"] = source
        judgement = details.get("agent_trace", [])
        rejections.extend(c["reason"] for t in judgement if t["agent"] in REJECTION_STAGES for c in t.get("rejected_claims", []))
        verdicts.append({"bank": bank, "status": details["status"], "reason": details.get("verification", {}).get("reason"),
                         "revisions": sum(t.get("agent") == "Reflection" for t in judgement),
                         "selected": len(details.get("claims", []))})
    for group in docs:
        for passage in group["excerpts"]:
            source = sources[passage["reference"]]
            if not (source["bank"] == group["bank"] and source["year"] == year and source["sha256"]
                    and passage["quote"] in source["excerpt"]):
                raise AssertionError(passage["reference"])
    return {"status": result["status"], "ms": result["elapsed_ms"], "rejected": len(rejections), "rejection_reasons": rejections,
            "revisions": sum(row["revisions"] for row in verdicts),
            "fallbacks": sum(row["status"] == "extractive_fallback" for row in verdicts),
            "substantive": sum(substantive(q, topic) for q in quotes), "excerpts": len(quotes), "documentary": verdicts,
            "scope_ok": result["plan"].get("banks") == banks and result["plan"].get("years") == [year],
            "covered_banks": sum(bool(d["excerpts"]) for d in docs)}


def summarize(rows):
    summary = {status: sum(row["status"] == status for row in rows) for status in ("completed", "partial")}
    summary.update({field: sum(row[field] for row in rows) for field in ("rejected", "revisions", "fallbacks", "substantive", "excerpts")})
    summary.update(mean_ms=round(mean(r["ms"] for r in rows)), median_ms=round(median(r["ms"] for r in rows)))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/api/assistant/ask"
    baseline = json.loads((ROOT / "docs/rapport/preuve-regressions-assistant.json").read_text("utf-8"))
    output = ROOT / "frontend/public/evaluation-documentaire.json"
    proof = ROOT / "docs/rapport/preuve-optimisation-documentaire.json"
    tests = []
    for row in baseline:
        if row["payload"]["research_mode"] == "auto" and row["case"] in range(3, 8):
            _, banks, year, _, topic = CASES[row["case"] - 1]
            tests.append((str(row["case"]), row["payload"], banks, year, topic, row["response"]))
    if len(tests) != 5:
        raise ValueError("The saved automatic baseline must contain the five target cases")
    for n, (question, banks, year, topic) in enumerate(HOLDOUT, 1):
        tests.append((f"N{n}", {"question": question, "research_mode": "auto"}, banks, year, topic, None))
    rows, full = [], []
    for name, payload, banks, year, topic, old in tests:
        request = Request(url, json.dumps(payload).encode("utf-8"), {"Content-Type": "application/json"})
        with urlopen(request, timeout=200) as response:
            result = json.load(response)
        for tool in result["results"]:
            data = tool["data"]
            if tool["tool"] != "analyst" and data.get("sources") and data.get("citation_method") != "indexed_sentence_ids":
                raise RuntimeError("The local API did not run the indexed sentence selector")
        row = {"case": name, "question": payload["question"], "before": observe(old, banks, year, topic) if old else None,
               "after": observe(result, banks, year, topic)}
        rows.append(row)
        full.append({"case": name, "payload": payload, "response": result})
        save(proof, full)
        save(output, rows)
        print(name, {k: v for k, v in row["after"].items() if k not in ("rejection_reasons", "documentary")}, flush=True)
    comparable = [row for row in rows if row["before"]]
    for phase in ("before", "after"):
        print(phase, summarize([row[phase] for row in comparable]))


if __name__ == "__main__":
    main()
