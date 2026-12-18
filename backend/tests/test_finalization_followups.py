from duomind_analyst.planner import plan_question
from duomind_assistant import AssistantRequest, make_plan


def test_structured_period_and_bank_references_do_not_replay_previous_intent():
    context = {"question": "Ancienne phrase parlant de Citigroup en 2022", "banks": ["JPM"],
               "recent_banks": ["JPM", "BAC"], "years": [2025], "quarters": [], "metrics": ["net_income"],
               "topics": [], "intent": "quantitative"}
    replacement = make_plan(AssistantRequest(question="Et en 2024 ?", context=context))
    assert (replacement["banks"], replacement["years"], replacement["metrics"]) == (["JPM"], [2024], ["net_income"])
    temporal = make_plan(AssistantRequest(question="Compare avec 2024", context=context))
    assert (temporal["banks"], temporal["years"], temporal["metrics"]) == (["JPM"], [2024, 2025], ["net_income"])
    compare = make_plan(AssistantRequest(question="Compare les deux banques en 2022 pour le risque de crédit.", context=context))
    assert [step["arguments"]["bank"] for step in compare["steps"]] == ["JPM", "BAC"]
    for question in ("Compare les deux banques", "Compare le risque de crédit de JPM en 2024"):
        assert not make_plan(AssistantRequest(question=question))["steps"]


def test_comparison_chain_preserves_banks_and_exact_period():
    context = None
    for question, tools, period in [
        ("Compare JPM et BAC en 2025", ["analyst"], []),
        ("Compare leurs actifs au Q2 2025", ["analyst"], [(2025, 2)]),
        ("Et au trimestre précédent ?", ["analyst"], [(2025, 1)]),
        ("Analyse les risques de crédit de ces deux banques", ["research_quarterly"] * 2, [(2025, 1)]),
    ]:
        plan = make_plan(AssistantRequest(question=question, context=context))
        assert plan["banks"] == ["JPM", "BAC"]
        assert plan["quarters"] == period
        assert [s["tool"] for s in plan["steps"]] == tools
        context = {"question": plan["resolved_question"], "banks": plan["banks"], "years": plan["years"]}
    for followup in ("Quelle est la source de cette valeur ?", "Pourquoi cette évolution ?"):
        plan = make_plan(AssistantRequest(question=followup, context=context))
        assert plan["clarification"] and not plan["steps"]


def test_shared_year_keeps_both_quarters_and_research_asks_for_one():
    question = "Compare total assets of JPM and BAC in Q2 and Q3 2025"
    periods = [(2025, 2), (2025, 3)]
    assert plan_question(question).quarters == periods
    assert make_plan(AssistantRequest(question=question))["quarters"] == periods
    for question in ("Risque de crédit BAC au Q2 et Q3 2025", "Risque de crédit BAC Q5 2025"):
        plan = make_plan(AssistantRequest(question=question))
        assert plan["clarification"] and not plan["steps"]


def test_causal_question_uses_documentary_tool_or_requests_filing_year():
    plan = make_plan(AssistantRequest(question="Why did JPM net income change in 2025?"))
    assert [s["tool"] for s in plan["steps"]] == ["analyst", "research_agentic"]
    assert "Why" in plan["steps"][1]["arguments"]["question"]
    question = "Why did credit risk at BAC change in Q2FY2025?"
    plan = make_plan(AssistantRequest(question=question))
    step, = plan["steps"]
    assert step["tool"] == "research_quarterly"
    assert step["arguments"]["question"] == question
    assert step["arguments"]["quarter"] == 2
    plan = make_plan(AssistantRequest(question="Why did JPM net income change between 2024 and 2025?"))
    assert plan["clarification"] and not plan["steps"]
