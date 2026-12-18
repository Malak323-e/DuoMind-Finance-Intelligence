"""Paired, offline SEC pilot. Runs only the six defined cases against local Ollama."""
import csv
import hashlib
import json
import sqlite3
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from documentary_reference import AnnualRegistry, check_documentary, strategy_pass
from duomind_research import agents, indexer
from duomind_research.citation_selection import candidates_for
from duomind_research.grounded_pipeline import ResearchOrchestrator, StructuredOllamaClient
from duomind_research.passages import performance_phrases
from duomind_research.risk_topics import risk_phrases

PROTOCOL = "stage54-v3-pilot"
ROOT = Path(__file__).resolve().parent
DB = ROOT / "data/duomind_sec_research.sqlite3"
OUT = ROOT.parent / "preuves-etape54"
ATTEMPTS = {"tools_once": 1, "tools_reflection": 2}
CASES = (
    ("Q26", "WFC", 2022, "credit risk", "What does WFC report about credit risk in 2022?"),
    ("N1", "BAC", 2023, "liquidity risk", "How does Bank of America describe liquidity risk management in its FY2023 report?"),
    ("N2", "C", 2024, "operational risk", "Quels éléments du risque opérationnel Citi décrit-elle dans son rapport annuel 2024 ?"),
    ("N3", "MS", 2023, "market risk", "Which market risk exposures does Morgan Stanley discuss for fiscal 2023?"),
    ("N4", "WFC", 2021, "credit risk", "Comment Wells Fargo décrit-elle le risque de crédit dans son rapport pour l’exercice 2021 ?"),
    ("N5", "JPM", 2024, "net income", "Why did net income change according to JPMorgan's 2024 annual report?"),
)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def immutable_connection(path):
    # The v3 runner is single-process and uses the live retrieval SQL, never a fixture.
    if path != DB or Path(f"{path}-wal").exists() and Path(f"{path}-wal").stat().st_size:
        raise RuntimeError("Need a stable local index with no uncheckpointed changes")
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    return con


class RecordedClient(StructuredOllamaClient):
    def __init__(self):
        super().__init__(timeout=18.0)  # router.multiagent_ask
        self.calls = []

    def installed_digest(self):
        if self.model != "llama3.2:3b":
            raise RuntimeError("This pilot requires local llama3.2:3b")
        with urllib.request.urlopen(self.base_url + "/api/tags", timeout=5) as response:
            models = json.load(response)["models"]
        return next(m["digest"] for m in models if m["name"] == self.model)

    def ask_structured(self, system, user, *, schema=None):
        options = self.generation_options(constrained=schema is not None)
        call = {"request_sha256": fingerprint([self.model, options, system, user, schema]),
                "options": options, "candidate_ids": (schema or {}).get("properties", {}).get(
                    "sentence_ids", {}).get("items", {}).get("enum", [])}
        self.calls.append(call)
        start = time.perf_counter()
        try:
            raw = super().ask_structured(system, user, schema=schema)
        except Exception as exc:
            call["error"] = type(exc).__name__
            raise
        finally:
            call["ms"] = round((time.perf_counter() - start) * 1000, 2)
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                call["selected_ids"] = parsed.get("sentence_ids")
        except ValueError:
            call["invalid_json"] = True
        return raw


def exact_selection(result, calls, year, question):
    """Require the selected IDs and offsets to match the final source and fiscal metadata."""
    if result.get("citation_method") != "indexed_sentence_ids":
        return None
    sources = {s["source_id"]: s for s in result["sources"]}
    selected = calls[-1].get("selected_ids") if calls else None
    if not isinstance(selected, list) or not result["claims"]:
        return False
    risk = risk_phrases(question)
    candidates = candidates_for([agents.Evidence(**s) for s in sources.values()],
                                risk or performance_phrases(question), risk=bool(risk))
    if list(candidates) != calls[-1]["candidate_ids"]:
        return False
    for c in result["claims"]:
        src = sources.get(c["source_id"])
        sid = c.get("sentence_id")
        if (not src or sid not in selected or sid not in candidates
                or (c["quote_start"], c["quote_end"]) != (candidates[sid].start, candidates[sid].end)
                or not sid.startswith(c["source_id"] + "-P")
                or c.get("document_fiscal_year") != year or src["year"] != year
                or not 0 <= c["quote_start"] < c["quote_end"] <= len(src["excerpt"])
                or src["excerpt"][c["quote_start"]:c["quote_end"]] != c["evidence_quote"]
                or c["text"] != c["evidence_quote"]):
            return False
    return True


def run_case(case, strategy, model, digest, registry):
    label, bank, year, topic, question = case
    model.calls = []
    engine = ResearchOrchestrator(DB, model=model, attempts=ATTEMPTS[strategy])
    start = time.perf_counter()
    # Change only the DB open mode to protect even the original WAL/SHM sidecars.
    with patch.object(agents, "read_connection", immutable_connection), \
            patch.object(indexer, "read_connection", immutable_connection):
        result = engine.answer(question, bank, year, multi_agent=True, rank_passages=True)
    elapsed = round((time.perf_counter() - start) * 1000, 2)
    trace = result["agent_trace"]
    checks = check_documentary(result, bank, year, topic, registry)
    matching = exact_selection(result, model.calls, year, question)
    verified = result["verification"].get("passed")
    row = dict(result, protocol=PROTOCOL, case=label, strategy=strategy, question=question,
               recorded_at_utc=datetime.now(timezone.utc).isoformat(),
               bank=bank, year=year, topic=topic, model=model.model, model_digest=digest,
               timeout_s=model.timeout, attempts_allowed=ATTEMPTS[strategy],
               source_sha256=fingerprint(result["sources"]), ms=elapsed, calls=model.calls,
               model_calls=len(model.calls), verified_citations=verified, selection_exact=matching,
               fallback=result["status"] == "extractive_fallback", checks=checks,
               partial=result["verification"].get("partial", False))
    row["success"] = strategy_pass(row, checks) and matching is True
    row["revisions"] = sum(t["agent"] == "Reflection" and t["status"] == "revised_request" for t in trace)
    row["corrected"] = row["success"] if row["revisions"] else None
    row["rejections"] = [r for t in trace if t["agent"] != "Reflection" for r in t.get("rejected_claims", [])]
    row["failed_attempts"] = sum(1 for t in trace if
        (t["agent"] == "VerificationAgent" and t["status"] == "rejected") or
        (t["agent"] == "AnalystAgent" and t["status"] in {"invalid_schema", "unavailable", "truncated"}) or
        (t["agent"] in {"CitationDisplayGuard", "CitationCoverageGuard"} and t["status"] == "rejected"))
    return row


def paired(a, b):
    keys = ("case", "model", "model_digest", "timeout_s", "question", "bank", "year", "plan",
            "sources", "citation_method")
    return (a.get("citation_method") == "indexed_sentence_ids" and all(a.get(k) == b.get(k) for k in keys)
            and bool(a["calls"]) == bool(b["calls"]) and (not a["calls"] or
                a["calls"][0]["request_sha256"] == b["calls"][0]["request_sha256"]))


def main():
    base = OUT / f"benchmark-{PROTOCOL}"
    paths = [base.with_suffix(ext) for ext in (".jsonl", ".json", ".csv")]
    if any(p.exists() for p in paths):
        raise FileExistsError("Pilot already recorded. Existing evidence is protected.")
    client, registry = RecordedClient(), AnnualRegistry()
    digest = client.installed_digest()
    rows = []
    with paths[0].open("x", encoding="utf-8") as log:
        for i, case in enumerate(CASES):
            # Alternate order to distribute cold starts and prompt-cache effects.
            order = list(ATTEMPTS) if i % 2 == 0 else list(reversed(ATTEMPTS))
            pair = []
            for strategy in order:
                row = run_case(case, strategy, client, digest, registry)
                pair.append(row)
                print(case[0], strategy, row["status"], row["success"], row["ms"], flush=True)
            comparable = paired(*pair) and client.installed_digest() == digest
            for row in pair:
                row["pair_matched"] = comparable
                rows.append(row)
                log.write(json.dumps(row, ensure_ascii=False) + "\n")
            log.flush()
            if not comparable:
                raise RuntimeError("Unmatched pilot inputs")
    with paths[1].open("x", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    with paths[2].open("x", encoding="utf-8", newline="") as f:
        fields = ("protocol", "case", "strategy", "question", "bank", "year", "model", "pair_matched",
                  "status", "success", "partial", "model_calls", "failed_attempts", "revisions",
                  "corrected", "fallback", "selection_exact", "ms", "source_sha256", "answer")
        writer = csv.DictWriter(f, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
