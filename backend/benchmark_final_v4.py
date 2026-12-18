"""Fixed 50-case benchmark, local Ollama only. Re-run --run to resume verified checkpoints."""
import argparse
import csv
import hashlib
import json
import os
import platform
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import benchmark_delivery as legacy
import benchmark_documentary_pilot as pilot
from benchmark_50 import CASES, RUNS
from documentary_reference import AnnualRegistry, strategy_pass
from documentary_reference_v4 import check_documentary
from duomind_research.grounded_pipeline import ResearchOrchestrator
from evaluate_finalization import documentary

PROTOCOL = "stage54-v4-final"
OUT = pilot.OUT / PROTOCOL
BACKUP = pilot.OUT / "sauvegarde-54.19"
STEM = "benchmark-50-" + PROTOCOL


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def store(path, value):
    """A stopped process can leave an incomplete temporary file, never a partial checkpoint."""
    if path.exists():
        if read(path) != value:
            raise ValueError(f"Existing output differs: {path.name}")
        return
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    with tmp.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.rename(path)


def schedule():
    """Keep structured pairs adjacent. Free chat runs as a separate block to limit context switching."""
    for case, spec in enumerate(CASES, 1):
        if spec[0] != "documentary":
            yield case, "assistant_documentary"
            continue
        yield case, "rag"
        order = list(pilot.ATTEMPTS)
        for strategy in (order if case % 2 else reversed(order)):
            yield case, strategy
    for case, spec in enumerate(CASES, 1):
        if spec[0] == "documentary":
            yield case, "llm_only"


def verify_inputs():
    for name in ("SHA256SUMS.txt", "inputs.sha256"):
        for line in (BACKUP / name).read_text("ascii").splitlines():
            digest, rel = line.split("  ")
            if sha(pilot.ROOT.parent / rel) != digest or (
                    name == "SHA256SUMS.txt" and sha(BACKUP / rel) != digest):
                raise ValueError(f"Reference changed: {rel}")
    original = read(pilot.OUT / "benchmark-50.json")
    keys = list(schedule())
    if (len(CASES) != 50 or len(keys) != len(set(keys)) or len(keys) != len(original)
            or len(keys) != 80 or set(keys) != set(RUNS) or
            {(r["case"], r["strategy"]) for r in original} != set(keys)):
        raise ValueError("The original 80 run keys are required")
    for r in original:
        group, question = RUNS[r["case"], r["strategy"]][:2]
        if (r["group"], r["question"], r["protocol"]) != (group, question, "stage54-v1"):
            raise ValueError("Question or protocol mismatch")


def local_json(model, endpoint):
    with urllib.request.urlopen(model.base_url + endpoint, timeout=5) as f:
        return json.load(f)


def load_state(model):
    models = local_json(model, "/api/ps")["models"]
    item = next((m for m in models if m["name"] == model.model), None)
    return {"resident": item is not None, **{k: item.get(k) for k in
            ("digest", "context_length", "size_vram") if item}}


def configuration(model):
    code = [Path(__file__), Path(__file__).with_name("documentary_reference_v4.py")]
    return dict(protocol=PROTOCOL, model=model.model, model_digest=model.installed_digest(),
                ollama=local_json(model, "/api/version")["version"], python=platform.python_version(),
                options=model.generation_options(constrained=True), timeout_s=model.timeout,
                free_options={"temperature": 0, "num_predict": 120}, free_timeout_s=90,
                schedule=list(map(list, schedule())), attempts=pilot.ATTEMPTS,
                code={p.name: sha(p) for p in code},
                inputs={n: sha(BACKUP / n) for n in ("SHA256SUMS.txt", "inputs.sha256")})


def preflight(model, registry):
    verify_inputs()
    config = configuration(model)
    with pilot.immutable_connection(pilot.DB) as con:
        documents = {(r["bank"], r["year"]): r["doc_type"]
                     for r in con.execute("SELECT bank,year,doc_type FROM filings")}
    numeric = {(b, spec[3], spec[4]) for spec in CASES if spec[4] for b in spec[2]}
    docs = {(b, spec[3]) for spec in CASES if spec[5] for b in spec[2]}
    for args in sorted(numeric):
        legacy.reference(*args)
    print("XBRL references ready:", len(numeric), flush=True)
    for bank, year in sorted(docs):
        if not registry.resolve(bank, year, documents[bank, year]):
            raise ValueError(f"No independent documentary reference for {bank} {year}")
    print("Audited HTML documents ready:", len(docs), flush=True)
    # Independent targeted check of recorded successes and the two prior causal fallbacks.
    examined = []
    for row in read(pilot.OUT / "benchmark-stage54-v3-pilot.json"):
        if row["case"] not in ("N5", "Q26"):
            continue
        checks = check_documentary(row, row["bank"], row["year"], row["topic"], registry,
                                   question=row["question"])
        if not checks["documentary_pass"] or strategy_pass(row, checks) != row["success"]:
            raise ValueError(f"Pilot controls failed: {row['case']}")
        examined.append([row["case"], row["strategy"], checks["displayed_quotes_valid"], row["success"]])
    if len(examined) != 4:
        raise ValueError("Incomplete pilot controls")
    return dict(config=config, numeric_references=len(numeric), documentary_references=len(docs),
                pilot_controls=examined, run_hash=pilot.fingerprint(config))


def checkpoint(path, signature, key, row=None):
    if row is not None:
        store(path, dict(signature=signature, row=row, digest=pilot.fingerprint(row)))
    if not path.exists():
        return None
    item = read(path)
    r = item["row"]
    if (item["signature"] != signature or item["digest"] != pilot.fingerprint(r)
            or (r["case"], r["strategy"]) != key or r["protocol"] != PROTOCOL
            or (r["group"], r["question"]) != RUNS[key][:2]):
        raise ValueError(f"Incompatible checkpoint: {path.name}")
    return r


def run_one(key, model, config, registry):
    case, strategy = key
    group, question, banks, year, metric, topic = spec = RUNS[key]
    started = time.perf_counter()
    if strategy in pilot.ATTEMPTS:
        row = pilot.run_case((case, banks[0], year, topic, question), strategy, model,
                             config["model_digest"], registry)
        checks = check_documentary(row, banks[0], year, topic, registry, question=question)
        row.update(checks=checks, tool_calls=1, mode="llm_sentence_selection",
                   success=strategy_pass(row, checks) and row["selection_exact"] is True)
        row["corrected"] = row["success"] if row["revisions"] else None
        return row
    if strategy == "llm_only":
        row = documentary(strategy, question, banks[0], year)
        row.update(ms=round((time.perf_counter() - started) * 1000, 2),
                   mode="free_generation_unverified", success=None, model_digest=config["model_digest"])
        return row
    with patch.object(pilot.agents, "read_connection", pilot.immutable_connection), \
            patch.object(pilot.indexer, "read_connection", pilot.immutable_connection):
        if strategy == "rag":
            row = ResearchOrchestrator(pilot.DB).answer(question, banks[0], year, False, rank_passages=True)
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            checks = check_documentary(row, banks[0], year, topic, registry, question=question)
            row.update(ms=elapsed, checks=checks, strategy=strategy, bank=banks[0], year=year, topic=topic,
                       mode="extractive_retrieval", tool_calls=1, model_calls=0, fallback=False)
            row["success"] = strategy_pass(row, checks)
            return row
        # Keep the exact original dollar, unit, period, XBRL locator and clarification tests.
        # Substitute only the documentary checks for the nested bank-specific results.
        def mixed_checks(data, bank, year, topic):
            return check_documentary(data, bank, year, topic, registry, question=question)

        with patch.object(legacy, "check_documentary", mixed_checks), \
                patch.object(legacy, "citations_pass", lambda c: c["documentary_pass"]):
            row = legacy.measure(spec, strategy)
        row["ms"] = round((time.perf_counter() - started) * 1000, 2)
        row["mode"] = {"mixed": "deterministic_and_extractive", "ambiguity": "clarification"}.get(
            group, "deterministic_financial")
        if row.get("research") and any(s["result"]["status"] != "documentary_retrieval" for s in row["research"]):
            row["success"] = False
        return row


def finalize(rows, folder):
    result = [dict(row) for row in rows]
    for case in {r["case"] for r in rows if r["strategy"] in pilot.ATTEMPTS}:
        pair = [r for r in result if r["case"] == case and r["strategy"] in pilot.ATTEMPTS]
        match = len(pair) == 2 and pilot.paired(*pair)
        for r in pair:
            r["pair_matched"] = match
    dest = folder / f"{STEM}.json"
    store(dest, result)
    table = dest.with_suffix(".csv")
    if not table.exists():
        tmp = table.with_name(f"{table.name}.{uuid.uuid4().hex}.tmp")
        fields = ["protocol", "sequence", "case", "strategy", "question", "mode", "status", "success"]
        fields.extend(sorted(set().union(*(r.keys() for r in result)) - set(fields)))
        with tmp.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                              for k, v in r.items()} for r in result)
        tmp.rename(table)
    print("Recorded", len(rows), "runs. Unmatched tool pairs:", sorted(
        {r["case"] for r in result if r.get("pair_matched") is False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Run preflight and resume the full local campaign")
    args = parser.parse_args()
    model, registry = pilot.RecordedClient(), AnnualRegistry()
    proof = preflight(model, registry)
    OUT.mkdir(exist_ok=True)
    store(OUT / "preflight.json", proof)
    print("Preflight passed:", proof["pilot_controls"], flush=True)
    if not args.run:
        return
    cfg = proof["config"]
    folder = OUT / "checkpoints"
    folder.mkdir(exist_ok=True)
    rows = []
    for sequence, key in enumerate(schedule(), 1):
        case, strategy = key
        group, question = RUNS[key][:2]
        path = folder / f"{case:02d}-{strategy}.json"
        row = checkpoint(path, proof["run_hash"], key)
        if row is None:
            uses_model = strategy in (*pilot.ATTEMPTS, "llm_only")
            before = load_state(model) if uses_model else None
            if uses_model and model.installed_digest() != cfg["model_digest"]:
                raise RuntimeError("Ollama model changed during the campaign")
            model.calls = []
            start = time.perf_counter()
            try:
                row = run_one(key, model, cfg, registry)
            except Exception as exc:
                row = dict(status="error", error_type=type(exc).__name__, success=None if strategy == "llm_only" else False,
                           ms=round((time.perf_counter() - start) * 1000, 2), calls=model.calls,
                           model_calls=1 if strategy == "llm_only" else len(model.calls))
            row.update(protocol=PROTOCOL, case=case, group=group, question=question, strategy=strategy,
                       sequence=sequence, recorded_at_utc=now(), load_before=before)
            if uses_model:
                try:
                    row["load_after"] = load_state(model)
                except OSError:
                    row["load_after"] = None
            row = checkpoint(path, proof["run_hash"], key, row)
            print(sequence, case, strategy, row["status"], row["success"], row["ms"], flush=True)
        rows.append(row)
    verify_inputs()
    finalize(rows, OUT)


if __name__ == "__main__":
    main()
