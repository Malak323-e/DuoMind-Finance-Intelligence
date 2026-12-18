import asyncio
import time
import unittest

from fastapi.testclient import TestClient

from duomind_assistant import AssistantRequest, make_plan, run
from main import app


class AssistantTests(unittest.TestCase):
    def plan(self, question, **kwargs):
        return make_plan(AssistantRequest(question=question, **kwargs))

    def test_quantitative_routes_to_analyst(self):
        plan = self.plan("Compare les revenus et le ROE de JPM et BAC en 2025")
        self.assertEqual([s["tool"] for s in plan["steps"]], ["analyst"])

    def test_followups_resolve_known_single_context(self):
        prior = {"question": "Résultat net de BAC en 2021"}
        later = self.plan("Et en 2025 ?", context=prior)
        self.assertEqual(later["banks"], ["BAC"])
        self.assertEqual(later["years"], [2025])
        self.assertEqual(later["metrics"], ["net_income"])
        self.assertIn("Résultat net", later["steps"][0]["arguments"]["question"])
        compare = self.plan("Compare avec JPMorgan", context=prior)
        self.assertEqual(compare["banks"], ["BAC", "JPM"])
        self.assertEqual(compare["years"], [2021])
        ratio = self.plan("Explique ce ratio", context={"question": "Quel est le ROE de BAC en 2021 ?"})
        self.assertEqual(ratio["banks"], ["BAC"])
        self.assertIn("ROE", ratio["steps"][0]["arguments"]["question"])

    def test_followup_requires_unambiguous_context(self):
        plan = self.plan("Et en 2025 ?", context={"question": "Résultat net de BAC entre 2020 et 2022"})
        self.assertTrue(plan["clarification"])
        self.assertEqual(plan["steps"], [])
        plan = self.plan("Compare avec JPM", context={"question": "Résultat net BAC et WFC en 2021"})
        self.assertTrue(plan["clarification"])
        self.assertEqual(plan["steps"], [])

    def test_context_returned_and_reused_by_execution(self):
        calls = []
        def fake(tool, arguments):
            calls.append((tool, arguments))
            return {"status": "ok", "verification": {"passed": True}}
        first = asyncio.run(run(AssistantRequest(question="Résultat net de BAC en 2021"), fake))
        context = first["conversation_context"]
        self.assertEqual(context["banks"], ["BAC"])
        self.assertEqual(context["years"], [2021])
        self.assertEqual(context["metrics"], ["net_income"])
        second = asyncio.run(run(AssistantRequest(question="Et en 2025 ?", context=context), fake))
        self.assertEqual(second["conversation_context"]["years"], [2025])
        self.assertIn("BAC en 2025", calls[-1][1]["question"])

    def test_example_questions_are_routed_without_guessing(self):
        cases = [
            ("Compare la rentabilité de JPMorgan et Bank of America en 2025.", 1),
            ("Montre l'évolution du résultat net de Wells Fargo entre 2020 et 2025.", 1),
            ("Compare les revenus, le résultat net et le ROE de JPMorgan et Bank of America en 2025.", 1),
            ("Quels sont les principaux risques de crédit mentionnés par Citigroup en 2025 ?", 1),
            ("Que dit Goldman Sachs sur le risque de marché en 2023 ?", 1),
            ("Compare la rentabilité de JPMorgan et Bank of America en 2025 et explique les principaux risques mentionnés dans leurs rapports.", 3),
            ("Compare les résultats financiers de Citigroup et Wells Fargo en 2024 et explique leur exposition au risque de crédit.", 3),
            ("Compare JPMorgan and Bank of America's profitability in 2025.", 1),
            ("What does Citigroup report about credit risk in 2025?", 1),
            ("Compare JPMorgan and Bank of America's financial performance in 2025 and explain their major reported risks.", 3),
            ("Que dit le rapport ?", 0),
            ("Compare le CET1 de JPMorgan et Bank of America en 2024.", 1),
        ]
        for question, count in cases:
            with self.subTest(question=question):
                plan = self.plan(question)
                self.assertEqual(len(plan["steps"]), count, plan)

    def test_mixed_routes_to_both_banks_and_analyst(self):
        plan = self.plan("Compare la rentabilité de JPM et BAC en 2025 et explique les risques")
        self.assertEqual([s["tool"] for s in plan["steps"]], ["analyst", "research_agentic", "research_agentic"])
        self.assertEqual([s["arguments"]["bank"] for s in plan["steps"][1:]], ["JPM", "BAC"])

    def test_documentary_mode_is_explicit(self):
        plan = self.plan("Montre les passages sur le risque de crédit de Citigroup en 2025")
        self.assertEqual(plan["steps"][0]["tool"], "research_documentary")
        self.assertEqual(plan["steps"][0]["arguments"]["bank"], "C")

    def test_three_research_modes_keep_identical_filters(self):
        question = "What does Citigroup report about credit risk in 2025?"
        plans = {mode: self.plan(question, research_mode=mode) for mode in ("auto", "documentary", "agentic")}
        self.assertEqual(plans["auto"]["steps"][0]["tool"], "research_agentic")
        self.assertEqual(plans["documentary"]["steps"][0]["tool"], "research_documentary")
        self.assertEqual(plans["agentic"]["steps"][0]["tool"], "research_agentic")
        self.assertEqual(plans["auto"]["steps"][0]["arguments"], plans["documentary"]["steps"][0]["arguments"])
        self.assertEqual(plans["auto"]["steps"][0]["arguments"], plans["agentic"]["steps"][0]["arguments"])

    def test_ambiguities_and_contradictions_do_not_call_tools(self):
        for question, kwargs in [
            ("Que dit le rapport ?", {}),
            ("Quelle est la meilleure banque en 2025 ?", {}),
            ("Risque de crédit Citigroup en 2025", {"bank": "JPM"}),
            ("Résultat net de JPM en 2027", {}),
            ("Résultat net de JPM", {}),
        ]:
            with self.subTest(question=question):
                plan = self.plan(question, **kwargs)
                self.assertTrue(plan["clarification"])
                self.assertEqual(plan["steps"], [])

    def test_preserves_research_fallback_and_ratio_decisions(self):
        def fake(tool, arguments):
            if tool == "analyst":
                return {"status": "partial", "comparability": [{"metric": "cet1", "allowed": False}], "narrative": "comparaison bloquée"}
            return {"status": "extractive_fallback", "answer": "[SEC:S1] extrait", "sources": [{"source_id": "S1"}], "verification": {"passed": False}}
        request = AssistantRequest(question="Compare le CET1 de JPM et BAC en 2025 et explique les risques")
        result = asyncio.run(run(request, fake))
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["results"][0]["data"]["comparability"][0]["allowed"])
        self.assertEqual(result["results"][1]["data"]["status"], "extractive_fallback")

    def test_tool_error_and_timeout_are_not_reported_as_success(self):
        def broken(tool, arguments):
            raise RuntimeError("unavailable")
        result = asyncio.run(run(AssistantRequest(question="Résultat net de JPM en 2025"), broken))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["trace"][0]["status"], "error")
        def slow(tool, arguments):
            time.sleep(0.05)
            return {"status": "ok"}
        result = asyncio.run(run(AssistantRequest(question="Résultat net de JPM en 2025"), slow, timeout=0.001))
        self.assertEqual(result["trace"][0]["status"], "timeout")
        self.assertEqual(result["results"], [])

    def test_no_evidence_and_partial_verification_are_partial(self):
        request = AssistantRequest(question="Risque de crédit de JPM en 2025")
        for data in ({"status": "no_evidence", "verification": {"passed": False}},
                     {"status": "generated_grounded_checks_passed", "verification": {"passed": True, "partial": True}}):
            with self.subTest(data=data):
                result = asyncio.run(run(request, lambda tool, args: data))
                self.assertEqual(result["status"], "partial")

    def test_financial_paragraph_localizes_the_verified_value_without_implying_publication(self):
        from assistant_synthesis import _financial_narrative

        rows = [{"metric": "net_income", "label": "Résultat net", "period": "FY2025",
                 "values": [{"bank": "JPM", "status": "available", "display": "57,0 Md$", "references": ["A1-E1"]}]}]
        self.assertEqual(_financial_narrative(rows, False), [{
            "text": "Sur l’exercice 2025, le résultat net de JPM s’établit à 57,0 Md$.", "references": ["A1-E1"],
        }])
        self.assertEqual(_financial_narrative(rows, True), [{
            "text": "In fiscal 2025, JPM’s net income was $57.0 billion.", "references": ["A1-E1"],
        }])

    def test_api_validation_and_clarification(self):
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/assistant/ask", json={"question": "x"}).status_code, 422)
            response = client.post("/api/assistant/ask", json={"question": "Que dit le rapport ?"})
            self.assertEqual(response.json()["status"], "clarification_needed")
            self.assertEqual(response.json()["trace"], [])


if __name__ == "__main__":
    unittest.main()
