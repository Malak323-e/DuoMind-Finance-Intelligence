"""Synthetic inputs only. Real Ollama observations are recorded separately in preuves-etape54."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from benchmark_documentary_pilot import exact_selection, paired
from duomind_research.agents import Evidence
from duomind_research.citation_selection import SentenceSelection, candidates_for
from duomind_research.grounded_pipeline import ResearchOrchestrator
from verify_documentary_pilot import fallback_display_exact

QUESTION = "How is credit risk monitored in the 2024 report?"
QUOTE = "In 2021, the bank monitored credit risk using exposure limits for individual counterparties."
SOURCE = Evidence("S1", "BAC", 2024, "synthetic.html", "TEST", None, "a" * 64, "10-K", 1,
                  "Earlier fragment. " + QUOTE + " Next fragment")
CANDIDATES = candidates_for([SOURCE], ("credit risk",), risk=True)


class Selector:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def ask_structured(self, system, user, *, schema):
        reply = next(self.replies)
        self.calls.append(dict(user=user, candidate_ids=schema["properties"]["sentence_ids"]["items"]["enum"],
                               selected_ids=reply["sentence_ids"]))
        return json.dumps(reply)


def answer(replies, source=SOURCE):
    model = Selector(replies)
    engine = ResearchOrchestrator(Path("unused"), model=model, attempts=len(replies))
    plan = engine.planner.plan(QUESTION, "BAC", 2024)
    plan["rank_complete_passages"] = True
    return engine.answer_from_evidence(QUESTION, plan, [source], [], True), model.calls


def test_year_is_a_document_label_and_history_is_intact():
    selection = SentenceSelection(sentence_ids=["S1-P1"])
    analysis, rejected = ResearchOrchestrator._selected_claims(selection, CANDIDATES)
    assert not rejected
    assert analysis.claims[0].text == "Exercice du rapport SEC 2024 | " + QUOTE
    result, calls = answer([selection.model_dump()])
    assert result["verification"]["passed"]
    claim, = result["claims"]
    assert claim["document_fiscal_year"] == 2024
    assert claim["evidence_quote"] == claim["text"] == QUOTE
    assert "2024" not in result["answer"] and "2021" in result["answer"]
    assert exact_selection(result, calls, 2024, QUESTION)


@pytest.mark.parametrize("field,value", [
    ("quote_end", 19), ("sentence_id", "S1-P9"), ("document_fiscal_year", 2020),
    ("text", "Invented text"), ("evidence_quote", QUOTE.replace("2021", "2024")),
])
def test_tampered_selection_cannot_pass(field, value):
    result, calls = answer([{"sentence_ids": ["S1-P1"]}])
    result["claims"][0][field] = value
    assert not exact_selection(result, calls, 2024, QUESTION)


@pytest.mark.parametrize("reply,reason", [
    ({"sentence_ids": ["S1-P99"]}, "UNKNOWN_SENTENCE_ID"),
    ({"sentence_ids": ["S2-P1"]}, "UNKNOWN_SENTENCE_ID"),
    ({"sentence_ids": ["S1-P1"], "evidence_quote": "Altered"}, "INVALID_STRUCTURED_OUTPUT"),
    ({"sentence_ids": []}, "MODEL_REPORTED_INSUFFICIENT_EVIDENCE"),
])
def test_fallback_after_invalid_or_empty_selection(reply, reason):
    result, calls = answer([reply])
    assert len(calls) == 1 and result["status"] == "extractive_fallback"
    assert not result["verification"]["passed"] and not result["claims"]
    assert reason in json.dumps(result["verification"])
    assert QUOTE in result["answer"] and "Altered" not in result["answer"]


def test_wrong_source_period_rejected_even_with_real_sentence():
    result, _ = answer([{"sentence_ids": ["S1-P1"]}], replace(SOURCE, year=2023))
    assert result["status"] == "extractive_fallback"
    assert result["verification"]["rejected_claims"][0]["reason"] == "WRONG_YEAR"


def test_revision_is_the_only_extra_opportunity():
    bad, good = {"sentence_ids": ["S1-P9"]}, {"sentence_ids": ["S1-P1"]}
    once, first = answer([bad])
    revised, second = answer([bad, good])
    assert first == second[:1] and once["status"] == "extractive_fallback"
    assert len(second) == 2 and "UNKNOWN_SENTENCE_ID" in second[1]["user"]
    assert revised["verification"]["passed"] and exact_selection(revised, second, 2024, QUESTION)
    assert sum(t["agent"] == "Reflection" for t in revised["agent_trace"]) == 1


def test_repeated_failure_keeps_fallback():
    result, calls = answer([{"sentence_ids": ["S9-P9"]}] * 2)
    assert len(calls) == 2 and result["status"] == "extractive_fallback" and not result["claims"]


def test_no_driver_display_never_promotes_fallback_or_accepts_altered_excerpt():
    question = "Why did net income change in 2024?"
    source = replace(SOURCE, excerpt="Earlier. Net income was reported for the full year in the annual report.")
    model = Selector([])
    engine = ResearchOrchestrator(Path("unused"), model=model)
    plan = engine.planner.plan(question, "BAC", 2024)
    plan["rank_complete_passages"] = True
    result = engine.answer_from_evidence(question, plan, [source], [], True)
    assert result["verification"]["reason"] == "NO_EXPLICIT_INCOME_DRIVER"
    assert not model.calls and result["status"] == "extractive_fallback"
    row = dict(result, fallback=True, question=question)
    assert fallback_display_exact(row)
    assert not fallback_display_exact(dict(row, answer=row["answer"].replace("was reported", "doubled")))
    assert not fallback_display_exact(dict(row, answer=row["answer"].replace("Aucune", "Une")))


def test_display_is_bound_to_selected_position_even_if_an_earlier_phrase_normalizes_identically():
    source = replace(SOURCE, excerpt="Earlier. " + QUOTE.replace("bank", "BANK") + " " + QUOTE)
    start = source.excerpt.rindex(QUOTE)
    candidate = replace(CANDIDATES["S1-P1"], source=source, start=start, end=start + len(QUOTE))
    locate = ResearchOrchestrator._citation_span
    assert locate(QUOTE, source.excerpt, ("credit risk",), selected=candidate) == (start, candidate.end)
    assert locate(QUOTE.replace("bank", "BANK"), source.excerpt, ("credit risk",), selected=candidate) is None


def test_mismatched_inputs_cannot_be_reported_as_a_pair():
    record = dict(citation_method="indexed_sentence_ids", model="local", sources=["S1"],
                  calls=[{"request_sha256": "original"}])
    assert paired(record, dict(record, attempts_allowed=2))
    assert not paired(record, dict(record, sources=["S2"]))
    assert not paired(record, dict(record, model="other"))
    assert not paired(record, dict(record, calls=[{"request_sha256": "other"}]))
