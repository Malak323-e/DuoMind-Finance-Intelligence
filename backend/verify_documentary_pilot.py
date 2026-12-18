"""Read-only cross-check of recorded v3 evidence, including application-specific fallbacks."""
import csv
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from benchmark_documentary_pilot import ATTEMPTS, CASES, OUT, PROTOCOL, exact_selection, fingerprint, paired
from documentary_reference import HEADERS, strategy_pass
from duomind_research.agents import Evidence
from duomind_research.grounded_pipeline import ResearchOrchestrator

PRECHECK_MESSAGES = {
    "NO_EXPLICIT_INCOME_DRIVER": "Aucune explication explicite de la variation du résultat net n'a été établie.",
    "NO_ELIGIBLE_SENTENCE": "Aucune phrase admissible à la sélection n'a été trouvée.",
}


def fallback_display_exact(row):
    """Supplement v2's fixed header parser; never change the raw checks or success."""
    reason = row["verification"].get("reason")
    explanation = PRECHECK_MESSAGES.get(reason, "Les affirmations générées n'ont pas passé tous les contrôles.")
    expected = ResearchOrchestrator._fallback(
        [Evidence(**s) for s in row["sources"]], row["question"],
        ranked=bool(row["plan"].get("rank_complete_passages")), explanation=explanation)
    header, *lines = row["answer"].split("\n\n")
    if reason not in PRECHECK_MESSAGES and header != HEADERS["extractive_fallback"]:
        return False
    if (not row["fallback"] or row["status"] != "extractive_fallback" or row["claims"]
            or expected != row["answer"] or not lines or len(lines) != min(3, len(row["sources"]))):
        return False
    for line, source in zip(lines, row["sources"]):
        prefix = f"[SEC:{source['source_id']}] "
        if not line.startswith(prefix) or not line[len(prefix):] or line[len(prefix):] not in source["excerpt"]:
            return False
    return True


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    backup = OUT / "sauvegarde-54.18.B"
    for name in ("SHA256SUMS.txt", "SQLite-original.sha256"):
        for line in (backup / name).read_text("ascii").splitlines():
            digest, rel = line.split("  ")
            if name == "SHA256SUMS.txt":
                assert sha(backup / rel) == digest
            if rel != "backend/duomind_research/grounded_pipeline.py":
                assert sha(OUT.parent / rel) == digest, rel
    base = OUT / f"benchmark-{PROTOCOL}"
    rows = json.loads(base.with_suffix(".json").read_bytes())
    assert rows == [json.loads(line) for line in base.with_suffix(".jsonl").read_bytes().splitlines()]
    with base.with_suffix(".csv").open(encoding="utf-8", newline="") as f:
        table = list(csv.DictReader(f))
    assert len(rows) == len(table) == len(CASES) * len(ATTEMPTS)
    baseline = json.loads((OUT / "benchmark-50.json").read_bytes())
    previous = {r["question"] for r in baseline}
    for label, bank, year, topic, question in CASES:
        group = [r for r in rows if r["case"] == label]
        assert len(group) == 2 and {r["strategy"] for r in group} == set(ATTEMPTS)
        assert paired(*group)
        assert all((r["bank"], r["year"], r["topic"], r["question"]) == (bank, year, topic, question)
                   for r in group)
        print(label, "existing" if question in previous else "new", "passages", len(group[0]["sources"]))
    for r, flat in zip(rows, table):
        assert r["protocol"] == PROTOCOL and r["pair_matched"]
        assert all(("" if r[k] is None else str(r[k])) == val for k, val in flat.items())
        assert r["source_sha256"] == fingerprint(r["sources"])
        assert r["model_calls"] == len(r["calls"]) <= ATTEMPTS[r["strategy"]]
        checks = r["checks"]
        assert all(checks[k] for k in ("bank_match", "year_match", "document_identity_match",
                   "accession_match", "sha256_match", "provenance_match", "passage_authentic",
                   "source_ids_unique", "citation_resolution", "topic_match"))
        assert checks["citations_valid"] == checks["citations"] > 0
        selection = exact_selection(r, r["calls"], r["year"], r["question"])
        assert r["selection_exact"] == selection
        assert r["success"] == (strategy_pass(r, checks) and selection is True)
        if r["fallback"]:
            assert not r["success"] and fallback_display_exact(r)
            print(r["case"], r["strategy"], r["verification"]["reason"],
                  "v2 display", checks["displayed_quotes_valid"], "direct matches", checks["citations"])
    for strategy in ATTEMPTS:
        sub = [r for r in rows if r["strategy"] == strategy]
        print(strategy, {k: sum(bool(r[k]) for r in sub) for k in ("success", "partial", "corrected", "fallback")})
        print("totals", {k: sum(r[k] for r in sub) for k in ("model_calls", "failed_attempts", "revisions")})
        print("rejections", Counter(e["reason"] for r in sub for e in r["rejections"]))
        print("median ms", statistics.median(r["ms"] for r in sub),
              "median when model called", statistics.median(r["ms"] for r in sub if r["model_calls"]))
    print("All checks passed, including original v1/v2 and database hashes.")


if __name__ == "__main__":
    main()
