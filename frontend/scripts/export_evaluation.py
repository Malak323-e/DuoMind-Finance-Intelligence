"""Offline static projection of signed-off benchmark evidence. No model or database imports."""
import csv
import hashlib
import json
import re
from pathlib import Path

FRONT = Path(__file__).resolve().parents[1]
ROOT = FRONT.parent
PROOFS = ROOT / "preuves-etape54"
FINAL = PROOFS / "stage54-v4-final"
OUT = FRONT / "public/evaluation"
SOURCES = {
    "v1": PROOFS / "benchmark-50",
    "v2": PROOFS / "benchmark-50-stage54-v2-rescore",
    "v3": PROOFS / "benchmark-stage54-v3-pilot",
    "v4": FINAL / "benchmark-50-stage54-v4-final",
}
csv.field_size_limit(10000000)
digests = {}
for manifest in (PROOFS / "sauvegarde-54.19/SHA256SUMS.txt", FINAL / "SHA256SUMS.txt"):
    for line in manifest.read_text("utf-8").splitlines():
        digest, name = line.split("  ")
        digests[ROOT / name] = digest


def verified(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digests[path]:
        raise ValueError(f"Unexpected digest: {path.name}")
    return data


def table(path):
    import io
    return list(csv.DictReader(io.StringIO(verified(path).decode("utf-8-sig"), newline="")))


def pick(obj, keys):
    return {k: obj[k] for k in keys.split() if k in obj}


def encoded(value):
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def export(name, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if re.search(r"[a-z]:\\\\|/Users/|/home/|localhost|127\.0\.0\.1|gsk_|api[_-]?key|password|authorization|\.env\b", text, re.I):
        raise ValueError(f"Private field detected in {name}")
    (OUT / name).write_text(text, encoding="utf-8", newline="\n")


def section(r, checks):
    trace = r.get("agent_trace", r.get("trace", []))
    return {
        **pick(r, "answer status verification claims"),
        "checks": checks,
        "trace": [pick(t, "agent tool status reason attempt feedback_source action rejected_claims elapsed_ms candidate_count retrieved discarded") for t in trace],
        "sources": [pick(s, "source_id chunk_id bank year doc_type document accession_number official_url sha256 excerpt") for s in r.get("sources", [])],
    }


def project(r):
    checks = r.get("checks", pick(r, "citations citations_valid unmatched_quotes topic_hits bank_period_match resolved_references documentary_pass displayed_quotes_valid provenance_match accession_match document_identity_match sha256_match passage_authentic displayed_quotes_authentic"))
    parts = [section(s["result"], s["checks"]) for s in r.get("research", [])]
    all_checks = [s["checks"] for s in parts] + ([checks] if r.get("group", "documentary") == "documentary" and checks else [])
    trace = r.get("agent_trace", r.get("trace", []))
    counts = {key: sum(c[key] for c in all_checks) for key in ("citations", "citations_valid", "displayed_quotes_valid", "topic_hits")
              if all_checks and all(key in c for c in all_checks)}
    if r.get("fallback") and r["success"]:
        raise ValueError("Fallback recorded as a success")
    summary = {
        **pick(r, "protocol case group question strategy ms success status model model_calls tool_calls numeric_hits numeric_total numeric_provenance_hits corrected fallback pair_matched"),
        **counts,
        "group": r.get("group", "documentary"),
        "rejections": sum(len(t.get("rejected_claims", [])) for t in trace if t.get("agent") != "Reflection"),
        "revisions": sum(t.get("agent") == "Reflection" and t["status"] == "revised_request" for t in trace),
        "resident": (r.get("load_before") or {}).get("resident"),
        "partial": bool((r.get("verification") or {}).get("partial")),
        "banks": sorted({s["bank"] for s in r.get("sources", [])} | set((r.get("plan") or {}).get("banks", []))),
    }
    details = {
        **section(r, checks), "research": parts, "clarification": r.get("plan", {}).get("clarification"),
        "facts": [pick(f, "id ticker period value unit metric concept document official_url accession_number sha256 fact_id context_id") for f in r.get("numeric_observed", [])],
        "calls": [pick(c, "selected_ids ms options error") for c in r.get("calls", [])],
        **pick(r, "recorded_at_utc load_before load_after bank_period_match topic_each_bank selection_exact"),
    }
    return summary, details


def main():
    OUT.mkdir(exist_ok=True)
    index = {}
    for version, base in SOURCES.items():
        rows = json.loads(verified(base.with_suffix(".json")))
        flat = table(base.with_suffix(".csv"))
        if len(rows) != len(flat):
            raise ValueError("Mismatched export sizes")
        summary, details = [], {}
        for r, x in zip(rows, flat):
            if any(encoded(r.get(k)) != v for k, v in x.items()):
                raise ValueError(f"JSON/CSV mismatch in {version} case {r['case']}")
            key = f"{r['case']}-{r['strategy']}"
            if key in details:
                raise ValueError(f"Duplicate case/strategy: {key}")
            item, details[key] = project(r)
            summary.append(item)
        index[version] = summary
        export(version + ".json", details)
        print(version, len(summary), "runs")
    config = json.loads(verified(FINAL / "preflight.json"))["config"]
    pilot = table(FINAL / "pilote-inedit-separe.csv")
    export("index.json", {"runs": index, "conditions": pick(config, "model ollama options free_options timeout_s attempts"),
                          "pilot": [pick(r, "case strategy displayed_valid_v4 success_v4") for r in pilot]})
    for name in ("comparaison-v1-v2-v4.csv", "metriques-v4.csv", "pilote-inedit-separe.csv"):
        (OUT / name).write_bytes(verified(FINAL / name))


if __name__ == "__main__":
    main()
