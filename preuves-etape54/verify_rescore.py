"""Check v1/v2 consistency from the Etape-54 root without rebuilding the reference."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

folder = Path("preuves-etape54")
b = json.loads((folder / "benchmark-50.json").read_text("utf-8-sig"))
csv.field_size_limit(10000000)
with (folder / "benchmark-50.csv").open(encoding="utf-8-sig", newline="") as f:
    c = list(csv.DictReader(f))
prefix = folder / "benchmark-50-stage54-v2-rescore"
for ext, digest in {
    ".csv": "835868208f5cca836aeb98d7f5e7748b92e633e247d3e69ca5ce9c85d8e8e968",
    ".json": "d1edb7863a0ede66a3db9c4930cd85c503bf715f8c5c4395e54c58585d7008a1",
}.items():
    assert hashlib.sha256(prefix.with_suffix(ext).read_bytes()).hexdigest() == digest
v = json.loads(prefix.with_suffix(".json").read_bytes())
with prefix.with_suffix(".csv").open(encoding="utf-8", newline="") as f:
    vc = list(csv.DictReader(f))
assert len(v) == len(vc) == len(b) == len(c) == 80


def encode(val):
    if val is None:
        return ""
    return json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)


for after, table, orig, old in zip(v, vc, b, c):
    assert after["protocol"] == "stage54-v2-rescore" and after["success_v1"] == orig["success"]
    for r, t in [(after, table), (orig, old)]:
        assert all(encode(r.get(k)) == val for k, val in t.items()) and r.keys() <= t.keys()
    for k, x in orig.items():
        if k in ("protocol", "success", "research", "topic_each_bank") or k in after.get(
            "checks_v1", {}
        ):
            continue
        assert x == after[k], k
    for k, x in after.get("checks_v1", {}).items():
        assert orig[k] == x
    if orig.get("research"):
        assert after["topic_each_bank_v1"] == orig["topic_each_bank"]
        assert len(after["research"]) == len(orig["research"])
        for pre, post in zip(orig["research"], after["research"]):
            assert pre["bank"] == post["bank"]
            assert pre["result"] == post["result"] and pre["checks"] == post["checks_v1"]
    if orig.get("fallback"):
        assert not after["success"]
print("v1/v2 inputs and outputs verified")
print("scope", Counter(r["rescore_scope"] for r in v))
print(
    "change",
    [
        (r["case"], r["strategy"], r["success_v1"], r["success"])
        for r in v
        if r["success_v1"] != r["success"]
    ],
)
print(
    "q26",
    [
        (
            r["strategy"],
            r["topic_hits"],
            r["displayed_quotes_valid"],
            r["documentary_pass"],
            r["success"],
        )
        for r in v
        if r["case"] == 26 and r["strategy"] != "llm_only"
    ],
)
for group in ("rag", "tools_once", "tools_reflection", "llm_only", "mixed", "overall"):
    rs = [r for r in v if r["strategy"] == group or r["group"] == group or group == "overall"]
    print(
        group,
        len(rs),
        sum(r["success_v1"] is True for r in rs),
        sum(r["success"] is True for r in rs),
        sum(r["success"] is None for r in rs),
    )
doc = [r for r in v if r["rescore_scope"] == "documentary"]
mixed = [s["checks"] for r in v for s in r.get("research", [])]
for name, rs in [
    ("documentary", doc),
    ("rag", [r for r in doc if r["strategy"] == "rag"]),
    ("fallback", [r for r in doc if r.get("fallback")]),
    ("generated", [r for r in doc if r["status"] == "generated_grounded_checks_passed"]),
    ("mixed", mixed),
]:
    print(
        name,
        len(rs),
        {
            k: sum(r[k] for r in rs)
            for k in (
                "citations",
                "resolved_references",
                "citations_valid",
                "displayed_quotes_valid",
                "topic_hits",
                "passages",
                "documentary_pass",
            )
        },
    )
print(
    "was",
    {
        k: sum(r["checks_v1"][k] for r in doc)
        for k in ("citations", "citations_valid", "topic_hits", "bank_period_match")
    },
)
d = folder / "sauvegarde-54.18.A"
for l in (d / "SHA256SUMS.txt").read_text().splitlines():
    h, p = l.split("  ")
    assert (
        h
        == hashlib.sha256((d / p).read_bytes()).hexdigest()
        == hashlib.sha256(Path(p).read_bytes()).hexdigest()
    )
print("10 hashes matched")
