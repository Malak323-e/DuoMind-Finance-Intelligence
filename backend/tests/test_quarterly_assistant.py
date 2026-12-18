from unittest.mock import patch

from duomind_assistant import AssistantRequest, _execute, make_plan


def test_quarterly_risk_question_never_routes_to_annual_research():
    plan = make_plan(AssistantRequest(question="What does BAC report about credit risk in Q2 2025?", research_mode="agentic"))
    assert plan["clarification"] is None
    assert plan["steps"][0]["tool"] == "research_quarterly"
    assert plan["steps"][0]["arguments"]["quarter"] == 2
    assert plan["steps"][0]["arguments"]["requested_mode"] == "agentic"


def test_quarterly_agentic_request_exposes_documentary_fallback():
    source = {"bank": "BAC", "year": 2025, "quarter": 2, "doc_type": "10-Q", "excerpt": "Original passage.", "document": "10q.html"}
    with patch("duomind_research.router.quarterly_search", return_value={"sources": [source]}):
        result = _execute("research_quarterly", {"question": "credit risk", "bank": "BAC", "year": 2025, "quarter": 2, "requested_mode": "agentic"})
    assert result["status"] == "extractive_fallback"
    assert result["execution_mode"] == "documentary"
    assert result["sources"][0]["source_id"] == "S1"
    assert "aucun appel LLM" in result["agent_trace"][0]["detail"]


def test_unspecified_quarter_or_q4_requires_clarification():
    for question in ("Quel risque de crédit trimestriel pour BAC en 2025 ?", "What is BAC credit risk in Q4 2025?"):
        assert make_plan(AssistantRequest(question=question))["clarification"]


def test_assistant_does_not_drop_an_explicit_quarterly_section():
    for question in ("Risque de crédit de BAC Q2 2025 dans la section Facteurs de risque",
                     "What does Item 3 say about BAC market risk in Q2 2025?"):
        plan = make_plan(AssistantRequest(question=question))
        assert "filtre par section" in plan["clarification"]
        assert not plan["steps"]
