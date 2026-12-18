import asyncio
import json

import pytest
from duomind_insights.orchestrator import InsightsOrchestrator
from unittest.mock import patch

from duomind_assistant import AssistantRequest, ask

def compare(question):
    with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
        return asyncio.run(ask(AssistantRequest(question=question, language="fr")))

def test_full_comparison_matrix_and_offline_provenance():
    for years, count in [("en 2025", 8), ("entre 2023 et 2025", 24)]:
        out = compare(f"Compare la rentabilité de JPM et BAC {years}")
        s = out["synthesis"]
        assert s["coverage"]["expected_cells"] == count
        assert s["coverage"]["available_cells"] == count
        assert s["briefing"]["coverage"]["missing"] == []
        assert s["briefing"]["provenance"]["mode"] == "deterministic"
        assert s["briefing"]["provenance"]["fallback_reason"] == "groq_not_configured"
        assert len({(x["bank"], row["metric"], row["period"]) for row in s["financial"] for x in row["values"]}) == count

def test_missing_value_is_explicit():
    s = compare("Compare la NIM de Goldman Sachs et de JPM en 2024")["synthesis"]
    assert s["coverage"]["expected_cells"] == 2
    assert s["coverage"]["unavailable_cells"] >= 1
    narrative = " ".join(p["text"] for p in s["narrative"]["fr"])
    assert "GS" in narrative and "JPM" in narrative
    assert any(v["bank"] == "GS" and v["status"] == "unavailable" and v["value"] is None
               for row in s["financial"] for v in row["values"])

def test_single_bank_still_has_a_sourced_answer():
    s = compare("Résultat net de BAC en 2025")["synthesis"]
    assert s["coverage"]["available_cells"] == 1
    assert s["financial"][0]["values"][0]["references"]


def selected_draft(ids):
    return json.dumps({"paragraphs": [
        {"topic": "overview" if i == 0 else "comparison", "frame": "", "context": None,
         "syntax": "separate", "fact_ids": [key]} for i, key in enumerate(dict.fromkeys(ids))]})


@pytest.mark.parametrize("omitted,repair", [("bank:BAC", True), ("metric:roa", False), ("period:FY2023", False)])
def test_reject_incomplete_numeric_answer(omitted, repair):
    engine = InsightsOrchestrator()
    received = []

    async def generate(*, context, feedback, **kwargs):
        received.append(feedback)
        if feedback and repair:
            return selected_draft([options[0] for options in context["coverage_slots"].values()])
        facts = context["facts"]
        if omitted == "bank:BAC":
            ids = [next(f[0] for f in facts if f[1] == m and f[2] == "level" and f[5][0][0] == "JPM")
                   for m in context["required_metrics"]]
        else:
            choices = [f for f in facts if omitted != "metric:" + f[1] and
                       all(omitted != "period:" + r[1] for r in f[5])]
            ids = [next(f[0] for f in choices if f[1] == m) for m in context["required_metrics"]
                   if any(f[1] == m for f in choices)]
        return selected_draft(ids)

    years = "entre 2023 et 2025" if omitted.startswith("period") else "en 2025"
    req = AssistantRequest(question="Compare la rentabilité de JPM et BAC " + years, language="fr")
    with patch("duomind_insights.assistant.orchestrator", engine), patch.dict("os.environ", {"GROQ_API_KEY": "test-only"}), patch.object(engine.provider, "generate", side_effect=generate):
        answer = asyncio.run(ask(req))["synthesis"]
        b = answer["briefing"]
        assert len(received) == 2 and omitted in received[1]
        assert omitted in b["coverage"]["prior_rejections"][0]
        assert b["coverage"]["complete"] and b["coverage"]["missing"] == []
        assert b["validation"]["attempts"] == 2
        assert b["provenance"]["mode"] == ("llm_selection" if repair else "deterministic")
        assert b["provenance"]["writer"] == "python"
        if repair:
            assert b["provenance"]["delivery"] == "model_call"
            cached = asyncio.run(ask(req))["synthesis"]["briefing"]["provenance"]
            assert cached["delivery"] == "cache" and cached["generated_at"] == b["provenance"]["generated_at"]
            assert len(received) == 2
        else:
            assert b["provenance"]["fallback_reason"] == "coverage_failed"
        paragraphs = answer["narrative"]["fr"]
        text = " ".join(p["text"] for p in paragraphs)
        assert all(bank in text for bank in ("JPM", "BAC"))
        assert all(p["references"] for p in paragraphs)
        if omitted.startswith("period"):
            assert all(year in text for year in ("2023", "2024", "2025"))
