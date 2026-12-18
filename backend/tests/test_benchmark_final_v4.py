"""Targeted offline tests. The archived N5 record is read only; no model calls."""
import json

import pytest

import benchmark_final_v4 as v4
from documentary_reference import AnnualRegistry, strategy_pass
from documentary_reference_v4 import check_documentary


@pytest.fixture(scope="module")
def registry():
    return AnnualRegistry()


@pytest.fixture
def causal():
    rows = v4.read(v4.pilot.OUT / "benchmark-stage54-v3-pilot.json")
    return next(r for r in rows if r["case"] == "N5" and r["strategy"] == "tools_once")


def score(row, registry):
    return check_documentary(row, row["bank"], row["year"], row["topic"], registry,
                             question=row["question"])


def test_fallback_is_authentic_but_never_generation(causal, registry):
    before = json.dumps(causal)
    checks = score(causal, registry)
    assert checks["documentary_pass"] and checks["fallback_format_verified"]
    assert checks["displayed_quotes_valid"] == checks["citations"] == 3
    assert not strategy_pass(causal, checks)
    assert not strategy_pass(dict(causal, fallback=False), checks)
    assert before == json.dumps(causal)


@pytest.mark.parametrize("attack", ["year", "number", "header", "reason", "ref", "order", "omit",
                                    "insert", "source", "claim", "shorten"])
def test_reject_forged_fallback(attack, causal, registry):
    row = causal
    blocks = row["answer"].split("\n\n")
    if attack == "year":
        row["sources"][0]["year"] -= 1
    elif attack == "number":
        blocks[-1] = blocks[-1].replace("58.5", "85.5")
    elif attack == "header":
        blocks[0] = "Une explication validée."
    elif attack == "reason":
        row["verification"]["reason"] = "NO_ELIGIBLE_SENTENCE"
    elif attack == "ref":
        blocks[1] = blocks[1].replace("S1", "S9")
    elif attack == "order":
        blocks[1], blocks[2] = blocks[2], blocks[1]
    elif attack == "omit":
        blocks.pop()
    elif attack == "insert":
        blocks.append("Unsupported commentary.")
    elif attack == "source":
        row["sources"][0]["excerpt"] += " Forged."
    elif attack == "claim":
        row["claims"] = [{"source_id": "S1", "evidence_quote": "Forged."}]
    elif attack == "shorten":
        blocks[1] = blocks[1][:-20]
    row["answer"] = "\n\n".join(blocks)
    assert not score(row, registry)["documentary_pass"]


def test_schedule_and_alternation():
    keys = list(v4.schedule())
    assert len(keys) == len(set(keys)) == 80 and set(keys) == set(v4.RUNS)
    structured = [(case, strategy) for case, strategy in keys if strategy in v4.pilot.ATTEMPTS]
    assert len(structured) == 20
    for i in range(0, 20, 2):
        assert structured[i][0] == structured[i+1][0]
        assert structured[i][1] != structured[i+1][1]
        if i:
            assert structured[i][1] != structured[i-2][1]


def test_interruption_resume_and_tamper(tmp_path):
    key = next(v4.schedule())
    spec = v4.RUNS[key]
    row = dict(protocol=v4.PROTOCOL, case=key[0], strategy=key[1], group=spec[0],
               question=spec[1], success=False)
    path = tmp_path / "test.json"
    (tmp_path / "test.json.old.tmp").write_bytes(b"{")
    assert v4.checkpoint(path, "config", key) is None
    v4.checkpoint(path, "config", key, row)
    assert v4.checkpoint(path, "config", key) == row
    with pytest.raises(ValueError):
        v4.checkpoint(path, "other", key)
    with pytest.raises(ValueError):
        v4.checkpoint(path, "config", key, dict(row, success=True))
    item = v4.read(path)
    item["row"]["success"] = True
    path.write_text(json.dumps(item), encoding="utf-8")
    with pytest.raises(ValueError):
        v4.checkpoint(path, "config", key)
