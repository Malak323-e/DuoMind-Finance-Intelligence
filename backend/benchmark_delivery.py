"""20-case offline-corpus benchmark; resume via stable case/strategy keys."""
import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from lxml import etree
from duomind_assistant import AssistantRequest, run
from evaluate_finalization import DOCUMENTARY_STRATEGIES, ROOT, documentary

OUT = ROOT / "frontend/public"
FILINGS = ROOT / "backend/.cache/sec_filings_catalogue"
OUTPUT = OUT / "evaluation-20.json"
PROTOCOL = 2
CONCEPTS = {"total_assets": "us-gaap:Assets", "total_liabilities": "us-gaap:Liabilities"}
CITATION = re.compile(r"\[SEC:([^\]]+)\]")
CASES = []


def case(group, question, banks=(), year=2025, metric="total_assets", topic=None):
    CASES.append((group, question, banks, year, metric, topic))


for b, y, m in [("JPM", 2025, "assets"), ("BAC", 2024, "assets"), ("GS", 2023, "assets"),
                ("C", 2025, "liabilities"), ("MS", 2024, "liabilities")]:
    case("financial", f"Total {m} {b} {y}", (b,), y, "total_"+m)
for b, y, topic in [("JPM", 2025, "credit risk"), ("BAC", 2024, "liquidity risk"), ("GS", 2023, "market risk"),
                    ("C", 2025, "credit risk"), ("MS", 2021, "liquidity risk")]:
    case("documentary", f"What does {b} report about {topic} in {y}?", (b,), y, None, topic)
for a, b, y in [("JPM", "BAC", 2025), ("GS", "MS", 2024), ("C", "BAC", 2023), ("JPM", "GS", 2021)]:
    case("comparison", f"Compare total assets of {a} and {b} in {y}", (a,b), y)
for a, b, y, topic in [("JPM", "BAC", 2025, "credit risk"), ("GS", "MS", 2024, "market risk"), ("C", "BAC", 2023, "liquidity risk")]:
    case("mixed", f"Compare total assets and {topic} of {a} and {b} in {y}", (a,b), y, topic=topic)
for q in ("Que dit le rapport ?", "Risque de crédit BAC Q4 2025", "Total assets JPM 2030"):
    case("ambiguity", q, metric=None)


@lru_cache(maxsize=40)
def filing(bank, year):
    paths = [p for p in FILINGS.glob(f"{bank}_{year}_[0-9]*.html") if not p.is_symlink()]
    if len(paths) != 1:
        raise ValueError(f"Expected one original 10-K for {bank} FY{year}, found {len(paths)}")
    path = paths[0]
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=50)
def reference(bank, year, metric):
    path, digest = filing(bank, year)
    doc = etree.parse(str(path), etree.HTMLParser())
    contexts = {c.get("id") for c in doc.iter("xbrli:context")
                if not list(c.iter("xbrli:segment")) and not list(c.iter("xbrli:scenario"))
                and any(e.text == f"{year}-12-31" for e in c.iter("xbrli:instant"))}
    units = {u.get("id") for u in doc.iter("xbrli:unit") if
             [(m.text or "").lower().split(":")[-1] for m in u.iter("xbrli:measure")] == ["usd"]}
    facts = []
    for e in doc.iter("ix:nonfraction"):
        if e.get("name") != CONCEPTS[metric] or e.get("contextref") not in contexts or e.get("unitref") not in units:
            continue
        raw = "".join(e.itertext()).replace(",", "").strip()
        decimals = e.get("decimals", "")
        if not re.fullmatch(r"\d+(?:\.\d+)?", raw):
            continue
        if decimals.upper() == "INF":
            tolerance = Decimal(0)
        elif re.fullmatch(r"-?\d+", decimals):
            tolerance = Decimal("0.5").scaleb(-int(decimals))
        else:
            continue
        value = Decimal(raw).scaleb(int(e.get("scale", "0")))
        if e.get("sign") == "-":
            value = -value
        locator = {"fact_id": e.get("id"), "context_id": e.get("contextref"), "decimals": decimals}
        facts.append((tolerance, value, locator))
    if not facts:
        raise ValueError(f"No independent reference: {bank} FY{year} {metric}")
    precision, value, locator = min(facts, key=lambda fact: fact[0])
    if any(abs(other - value) > tolerance or (tolerance == precision and other != value)
           for tolerance, other, _ in facts):
        raise ValueError(f"Conflicting independent references: {bank} FY{year} {metric}")
    return {"bank": bank, "year": year, "metric": metric, "usd": format(value, "f"),
            "fact": locator["fact_id"], "context_id": locator["context_id"], "decimals": locator["decimals"],
            "equivalent_locators": [loc for _, other, loc in facts if other == value],
            "document": path.name, "sha256": digest}


def check_documentary(result, bank, year, topic):
    path, digest = filing(bank, year)
    sources = result["sources"]
    citations = CITATION.findall(result["answer"])
    in_scope = {s["source_id"]: s for s in sources if
                (s["bank"], s["year"], s["doc_type"], s["document"], s["sha256"]) ==
                (bank, year, "10-K", path.name, digest)}
    return {
        "bank_period_match": bool(sources) and len(in_scope) == len(sources),
        "citations": len(citations),
        "citations_valid": sum(ref in in_scope for ref in citations),
        "topic_hits": sum(topic in in_scope[ref]["excerpt"].casefold() for ref in set(citations) & in_scope.keys()),
        "passages": len(sources),
        "unmatched_quotes": sum(not any(s["source_id"] == c["source_id"] and c["evidence_quote"] in s["excerpt"]
                                         for s in sources) for c in result.get("claims", [])),
    }


def citations_pass(checks):
    return (checks["bank_period_match"] and checks["citations"] > 0 and
            checks["citations"] == checks["citations_valid"] and checks["topic_hits"] > 0 and
            checks["unmatched_quotes"] == 0)


def measure(spec, strategy):
    group, q, banks, year, metric, topic = spec
    if group == "documentary":
        row = documentary(strategy, q, banks[0], year)
        if strategy == "llm_only":
            return {**row, "success": None}
        row.update(check_documentary(row, banks[0], year, topic))
        expected_status = "documentary_retrieval" if strategy == "rag" else "generated_grounded_checks_passed"
        row["success"] = row["status"] == expected_status and citations_pass(row)
        return row
    data = asyncio.run(run(AssistantRequest(question=q, research_mode="documentary")))
    items = [r["data"] for r in data["results"]]
    cells = [c for r in items for block in r.get("results",[]) for c in block["cells"]]
    observed = [e for r in items for e in r.get("evidence", []) if e.get("metric") == metric]
    gold = [reference(b, year, metric) for b in banks] if metric else []
    def matches_value(cell, ref):
        return (cell.get("value") == ref["usd"] and cell.get("unit") == "USD" and
                (cell.get("ticker"), cell.get("metric"), cell.get("period")) == (ref["bank"], metric, f"FY{year}"))

    exact = sum(any(c.get("status") == "ok" and matches_value(c, g) for c in cells) for g in gold)
    provenance = sum(any(matches_value(e, g) and e.get("concept") == CONCEPTS[metric] and
                         (e.get("document"), e.get("sha256")) == (g["document"], g["sha256"]) and
                         any(all(e.get(k) == v for k, v in loc.items()) for loc in g["equivalent_locators"])
                         for e in observed) for g in gold)
    research = [{"bank": r["arguments"]["bank"], "result": r["data"],
                 "checks": check_documentary(r["data"], r["arguments"]["bank"], year, topic)}
                for r in data["results"] if topic and r["tool"] == "research_documentary"]
    topic_ok = (sorted(r["bank"] for r in research) == sorted(banks) and
                all(citations_pass(r["checks"]) for r in research)) if topic else None
    scope = (set(data["plan"].get("banks", [])) == set(banks) and data["plan"].get("years") == [year]
             and all(c.get("ticker") in banks and c.get("period") == f"FY{year}" for c in cells)) if banks else None
    success = (data["status"] == "clarification_needed" and not data["trace"]) if not banks else (
        scope and exact == provenance == len(gold) and topic_ok is not False and data["status"] == "completed")
    return {"status": data["status"], "trace": data["trace"], "plan": data["plan"], "tool_calls": len(data["trace"]),
            "model_calls": 0, "reference": gold, "numeric_observed": observed, "numeric_hits": exact,
            "numeric_provenance_hits": provenance, "numeric_total": len(gold), "bank_period_match": scope,
            "success": success, "topic_each_bank": topic_ok, "research": research}


def save(rows, dest):
    for path in (dest.with_suffix(".csv"), dest):
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf8", newline="") as f:
            if path == dest:
                json.dump(rows, f, ensure_ascii=False, indent=2)
            else:
                cols = sorted({k for row in rows for k in row})
                w = csv.DictWriter(f, cols)
                w.writeheader()
                w.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                             for k, v in row.items()} for row in rows)
        os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=len(CASES) * len(DOCUMENTARY_STRATEGIES))
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    dest = args.output
    if args.limit < 1 or dest.suffix != ".json":
        parser.error("use a positive --limit and a .json output path")
    runs = {(i, strategy): spec for i, spec in enumerate(CASES, 1)
            for strategy in (DOCUMENTARY_STRATEGIES if spec[0] == "documentary" else ("assistant_documentary",))}
    rows = json.loads(dest.read_text(encoding="utf8")) if dest.exists() else []
    done = set()
    for row in rows:
        key = (row["case"], row["strategy"])
        if (row.get("protocol") != PROTOCOL or key not in runs or key in done or
                row["question"] != runs[key][1] or row["group"] != runs[key][0]):
            parser.error("incompatible checkpoint; preserve it and use a new --output path")
        done.add(key)
    pending = [(key, spec) for key, spec in runs.items() if key not in done]
    for (i, strategy), spec in pending[:args.limit]:
        start = time.perf_counter()
        try:
            result = measure(spec, strategy)
        except Exception as exc:
            result = {"status": "error", "error": type(exc).__name__, "error_detail": str(exc), "success": False}
        rows.append({"protocol": PROTOCOL, "case": i, "group": spec[0], "question": spec[1], "strategy": strategy,
                     "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "ms": round(1000 * (time.perf_counter() - start)), **result})
        save(rows, dest)
        print(i, strategy, result["status"], flush=True)
    if rows and not pending:
        save(rows, dest)
    print(f"{len(rows)}/{len(runs)} executions recorded", flush=True)


if __name__=="__main__":
    main()
