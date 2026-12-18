"""Rescore the frozen stage54-v1 exports offline. Never run the benchmark."""
import csv
import hashlib
import json
import re
from pathlib import Path

from documentary_reference import AnnualRegistry, check_documentary, strategy_pass

FOLDER = Path(__file__).resolve().parents[1] / "preuves-etape54"
PROTOCOL = "stage54-v2-rescore"
BASELINE = {
    "json": "b099c89a5202a32d9720e04f9daa09cb8d006f5aed75d915bb458084f70f5f81",
    "csv": "9123575f775e32463816c3f1a33ceab65de03dc65b5487cd5ddd52ad967008fe",
}


def read_originals(folder):
    inputs = {}
    for ext, digest in BASELINE.items():
        raw = (folder / f"benchmark-50.{ext}").read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Original stage54-v1 {ext} differs from the frozen reference")
        inputs[ext] = raw
    return json.loads(inputs["json"])


def _targets(row):
    # Parse only the two signed-off question templates. Never infer targets from retrieved sources.
    if row["group"] == "documentary":
        m = re.fullmatch(r"What does ([A-Z]+) report about (.+) in (\d{4})\?", row["question"])
        if m:
            return [m[1]], int(m[3]), m[2]
    if row["group"] == "mixed":
        m = re.fullmatch(r"Compare total assets and (.+) of ([A-Z]+) and ([A-Z]+) in (\d{4})", row["question"])
        if m:
            return [m[2], m[3]], int(m[4]), m[1]
    raise ValueError(f"Unknown documentary question format in case {row['case']}")


def rescore(row, registry):
    if row["protocol"] != "stage54-v1":
        raise ValueError("Only stage54-v1 can be rescored")
    out = dict(row, protocol=PROTOCOL, original_protocol=row["protocol"], success_v1=row["success"],
               rescore_scope="unchanged")
    if row["group"] == "documentary" and row["strategy"] != "llm_only":
        banks, year, topic = _targets(row)
        checks = check_documentary(row, banks[0], year, topic, registry)
        out["checks_v1"] = {key: row[key] for key in checks if key in row}
        out.update(checks, rescore_scope="documentary", success=strategy_pass(row, checks))
    elif row["group"] == "mixed":
        banks, year, topic = _targets(row)
        if sorted(s["bank"] for s in row["research"]) != sorted(banks):
            raise ValueError(f"Unexpected mixed banks for case {row['case']}")
        research = [dict(s, checks_v1=s["checks"],
                         checks=check_documentary(s["result"], s["bank"], year, topic, registry))
                    for s in row["research"]]
        ok = all(s["checks"]["documentary_pass"] and s["result"]["status"] == "documentary_retrieval"
                 for s in research)
        # Retain the original financial and scope verdicts. No XBRL calculation is rerun.
        if row["topic_each_bank"] is not True:
            raise ValueError("Cannot isolate original financial verdict")
        out.update(research=research, rescore_scope="mixed_documentary_only",
                   topic_each_bank_v1=row["topic_each_bank"], topic_each_bank=ok,
                   success=row["success"] and ok)
    return out


def publish(folder, rows):
    """Refuse existing files even when a previous export was only partially written."""
    dest = folder / f"benchmark-50-{PROTOCOL}.json"
    table = dest.with_suffix(".csv")
    if dest.exists() or table.exists():
        raise FileExistsError("Existing v2 export protected")
    with dest.open("x", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    with table.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, sorted({key for row in rows for key in row}))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                             for key, v in row.items()})


if __name__ == "__main__":
    originals = read_originals(FOLDER)
    registry = AnnualRegistry()
    output = []
    for original in originals:
        scored = rescore(original, registry)
        output.append(scored)
        if scored["rescore_scope"] != "unchanged":
            print(scored["case"], scored["strategy"], scored.get("documentary_pass", scored.get("topic_each_bank")),
                  scored["success_v1"], "->", scored["success"], flush=True)
    if read_originals(FOLDER) != originals:
        raise ValueError("Reference changed during rescoring")
    publish(FOLDER, output)
