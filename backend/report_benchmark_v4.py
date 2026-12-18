"""Offline reconciliation and descriptive tables. No generation or repeat benchmark."""
import csv
import io
import json
import statistics
from collections import Counter
from pathlib import Path

import benchmark_final_v4 as v4
import benchmark_documentary_pilot as pilot
from documentary_reference import AnnualRegistry, strategy_pass
from documentary_reference_v4 import check_documentary

OUT = v4.OUT


def encode(x):
    if isinstance(x, (dict, list)):
        return json.dumps(x, ensure_ascii=False)
    return "" if x is None else str(x)


def reconcile():
    v4.verify_inputs()
    meta = v4.read(OUT / "preflight.json")
    assert meta["run_hash"] == pilot.fingerprint(meta["config"])
    for name, digest in meta["config"]["code"].items():
        assert v4.sha(pilot.ROOT / name) == digest
    rows = v4.read(OUT / f"{v4.STEM}.json")
    csv.field_size_limit(10000000)
    with (OUT / f"{v4.STEM}.csv").open(encoding="utf-8", newline="") as f:
        flat = list(csv.DictReader(f))
    assert len(rows) == len(flat) == len(list((OUT / "checkpoints").glob("*.json"))) == 80
    for i, (key, row, record) in enumerate(zip(v4.schedule(), rows, flat), 1):
        n, strategy = key
        original = v4.checkpoint(OUT / "checkpoints" / f"{n:02d}-{strategy}.json", meta["run_hash"], key)
        assert original == {k: x for k, x in row.items() if k != "pair_matched"}
        assert row["sequence"] == i and row.keys() <= record.keys()
        assert all(encode(row.get(k)) == value for k, value in record.items())
        if row.get("fallback") or row["status"] == "extractive_fallback":
            assert not row["success"]
        if row["status"] == "error":
            continue
        if strategy in pilot.ATTEMPTS:
            assert row["attempts_allowed"] == pilot.ATTEMPTS[strategy]
            assert row["model_calls"] == len(row["calls"]) <= row["attempts_allowed"]
            assert row["model_digest"] == meta["config"]["model_digest"]
            assert row["source_sha256"] == pilot.fingerprint(row["sources"])
            assert all(c["options"] == meta["config"]["options"] for c in row["calls"])
            exact = pilot.exact_selection(row, row["calls"], row["year"], row["question"])
            assert exact == row["selection_exact"]
            assert row["success"] == (strategy_pass(row, row["checks"]) and exact is True)
        if strategy == "llm_only":
            assert row["success"] is None
        if strategy == "rag":
            assert row["success"] == strategy_pass(row, row["checks"])
        if row.get("numeric_total"):
            assert row["numeric_hits"] <= row["numeric_total"]
            assert row["numeric_provenance_hits"] <= row["numeric_total"]
    for case in range(21, 31):
        pair = [r for r in rows if r["case"] == case and r["strategy"] in pilot.ATTEMPTS]
        assert len(pair) == 2 and all(r["pair_matched"] == pilot.paired(*pair) for r in pair)
    return rows


def line(group, rows):
    assessed = [r for r in rows if r["success"] is not None]
    latencies = [r["ms"] for r in rows]
    checks = [r["checks"] for r in rows if r.get("checks")]
    checks += [s["checks"] for r in rows for s in r.get("research", [])]
    return dict(group=group, runs=len(rows), assessed=len(assessed),
                success=sum(r["success"] for r in assessed),
                numeric_total=sum(r.get("numeric_total", 0) for r in rows),
                numeric_hits=sum(r.get("numeric_hits", 0) for r in rows),
                provenance=sum(r.get("numeric_provenance_hits", 0) for r in rows),
                citations=sum(c["citations"] for c in checks),
                citations_valid=sum(c["citations_valid"] for c in checks),
                displayed_valid=sum(c["displayed_quotes_valid"] for c in checks),
                topic_hits=sum(c["topic_hits"] for c in checks),
                documentary_pass=sum(c["documentary_pass"] for c in checks),
                documentary_total=len(checks),
                rejections=sum(len(r.get("rejections", [])) for r in rows),
                failed_attempts=sum(r.get("failed_attempts", 0) for r in rows),
                revisions=sum(r.get("revisions", 0) for r in rows),
                corrected=sum(r.get("corrected") is True for r in rows),
                partial=sum(bool(r.get("partial")) for r in rows),
                fallbacks=sum(r.get("status") == "extractive_fallback" for r in rows),
                model_calls=sum(r["model_calls"] for r in rows),
                tool_calls=sum(r.get("tool_calls", 0) for r in rows),
                min_ms=min(latencies), median_ms=round(statistics.median(latencies), 3),
                mean_ms=round(statistics.mean(latencies), 3), max_ms=max(latencies))


def output(name, rows):
    target = OUT / name
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    content = buf.getvalue().encode("utf-8")
    if target.exists():
        assert content == target.read_bytes()
    else:
        with target.open("xb") as f:
            f.write(content)


def main():
    rows = reconcile()
    group = lambda r: r["strategy"] if r["group"] == "documentary" else r["group"]
    groups = list(dict.fromkeys(map(group, rows)))
    summary = [line(g, [r for r in rows if group(r) == g]) for g in groups] + [line("all", rows)]
    output("metriques-v4.csv", summary)
    baselines = [v4.read(pilot.OUT / f"benchmark-50{suffix}.json") for suffix in ("", "-stage54-v2-rescore")]
    by_key = [{(r["case"], r["strategy"]): r for r in version} for version in baselines]
    comparison = []
    for r in rows:
        key = r["case"], r["strategy"]
        a, b = [version[key] for version in by_key]
        assert a["question"] == b["question"] == r["question"]
        comparison.append(dict(case=key[0], strategy=key[1], question=r["question"],
            v1=a["success"], v2=b["success"], v4=r["success"], status_v1=a["status"], status_v4=r["status"],
            calls_v1=a["model_calls"], calls_v4=r["model_calls"], ms_v1=a["ms"], ms_v4=r["ms"]))
    output("comparaison-v1-v2-v4.csv", comparison)
    new = []
    registry = AnnualRegistry()
    for r in v4.read(pilot.OUT / "benchmark-stage54-v3-pilot.json"):
        if r["case"] == "Q26":
            continue
        c = check_documentary(r, r["bank"], r["year"], r["topic"], registry, question=r["question"])
        assert r["question"] not in {s["question"] for s in rows}
        new.append(dict(case=r["case"], strategy=r["strategy"], question=r["question"], protocol=r["protocol"],
                        status=r["status"], success_v3=r["success"], model_calls=r["model_calls"], ms_v3=r["ms"],
                        citations=c["citations"], displayed_valid_v3=r["checks"]["displayed_quotes_valid"],
                        displayed_valid_v4=c["displayed_quotes_valid"], documentary_pass_v4=c["documentary_pass"],
                        success_v4=strategy_pass(r, c) and r["selection_exact"] is True))
    assert len(new) == 10
    output("pilote-inedit-separe.csv", new)
    print("Reconciled", len(rows), "runs /", len(new), "separate archived pilot results")
    for dataset in [*baselines, rows]:
        docs = [r for r in dataset if r["group"] == "documentary" and r["strategy"] in pilot.ATTEMPTS]
        print(dataset[0]["protocol"], "assessed/success", sum(r["success"] is not None for r in dataset),
              sum(r["success"] is True for r in dataset), "structured calls", sum(r["model_calls"] for r in docs),
              "rejections", sum(len(t.get("rejected_claims", [])) for r in docs
              for t in r.get("agent_trace", r.get("trace", [])) if t["agent"] != "Reflection"),
              "revisions", sum(t["agent"] == "Reflection" for r in docs for t in r.get("agent_trace", r.get("trace", []))),
              "corrections", sum(r["corrected"] is True for r in docs))
    print("Errors", Counter(r.get("error_type") for r in rows if r["status"] == "error"))
    print("Unmatched pairs", sorted({r["case"] for r in rows if r.get("pair_matched") is False}))


if __name__ == "__main__":
    main()
