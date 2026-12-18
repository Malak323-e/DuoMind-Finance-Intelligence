import asyncio
import json
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, patch

import groq
import httpx
from fastapi.testclient import TestClient

from duomind_insights.models import Collection, Comparison, InsightsRequest, Record, Source
from duomind_insights.orchestrator import AIInsightsAgent, InsightsOrchestrator, ProviderUnavailable
from filing_discovery import local_audit_path
from main import app


def draft(fact_id="F1", **extra):
    prose = extra.pop("prose", f"[{fact_id}]")
    return json.dumps({"observations": [{"fact_id": fact_id, "emphasis": "plain", "reading": None, **extra}],
                       "paragraphs": [{"topic": "overview", "prose": prose}],
                       "follow_up": None})


def scoped_data(value="2000000000"):
    first = Record("net_income", "BAC", "FY2025", Decimal("0"), "USD", "published",
                   sources=(Source("BAC", "0000070858-26-000001", "https://www.sec.gov/Archives/bac"),))
    second = Record("net_income", "JPM", "FY2025", Decimal(value), "USD", "published",
                    sources=(Source("JPM", "0000019617-26-000001", "https://www.sec.gov/Archives/jpm"),))
    return Collection(records=[first, second],
                      comparisons=[Comparison("gap", first, second, second.value, "USD")])


class TestFinancialInsights(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = patch.dict("os.environ", {"GROQ_API_KEY": "test-only", "GROQ_MODEL": "test-model"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.orchestrator = InsightsOrchestrator()
        self.orchestrator.collection.collect = AsyncMock(side_effect=lambda _: scoped_data())
        self.provider = AsyncMock(return_value=draft())
        self.orchestrator.provider.generate = self.provider
        self.scope = InsightsRequest(view="snapshot", banks=["JPM", "BAC"], metrics=["net_income"])

    async def test_rejects_model_numbers_then_renders_exact_bank_period_unit_and_sources(self):
        self.provider.side_effect = [draft(amount="2.0 bn for MS in FY2024"), draft(reading="profitability")]
        result = await self.orchestrator.run(self.scope)
        self.assertEqual((result.status, result.origin), ("validated", "groq"))
        self.assertEqual(result.validation["attempts"], 2)
        self.assertTrue(result.validation["corrected"])
        self.assertEqual({source.bank for source in result.insights[0].sources}, {"JPM", "BAC"})
        self.assertEqual((result.insights[0].amount, result.insights[0].unit), ("2000000000", "USD"))
        self.assertIn("l’exercice 2025", result.insights[0].text)
        self.assertIn("JPM dépasse BAC de 2 Md USD", result.insights[0].text)
        self.assertIn("rentabilité", result.insights[0].text)
        self.assertNotIn("FY2024", result.insights[0].text)
        self.assertTrue(self.provider.call_args.kwargs["feedback"])

    async def test_unknown_fact_and_unrelated_financial_reading_trigger_labeled_fallback(self):
        self.provider.side_effect = [draft("F99"), draft(reading="capital")]
        result = await self.orchestrator.run(self.scope)
        self.assertEqual((result.status, result.origin), ("not_validated", "deterministic"))
        self.assertEqual(self.provider.await_count, 2)
        self.assertEqual(result.hypotheses, [])
        self.assertEqual(result.validation["status"], "failed")
        self.assertTrue((await self.orchestrator.run(self.scope)).cached)
        self.assertEqual(self.provider.await_count, 2)

    async def test_narrative_rejects_unsupported_claims_and_reuses_rendered_prose(self):
        self.provider.side_effect = [
            draft(prose="Pour la rentabilité : [F1] Les actifs doublent grâce aux acquisitions."),
            draft(prose="Pour la rentabilité : [F1] [C_profitability]"),
        ]
        result = await self.orchestrator.run(self.scope)
        self.assertEqual(result.origin, "groq")
        self.assertTrue(result.validation["corrected"])
        paragraph, = result.narrative
        self.assertEqual(paragraph.fact_ids, ["F1"])
        self.assertIn("Pour la rentabilité", paragraph.text)
        self.assertIn("2 Md USD", paragraph.text)
        self.assertNotIn("acquisitions", paragraph.text)

    async def test_narrative_rejects_unsourced_context_and_unvalidated_ratios(self):
        self.provider.side_effect = [draft(prose="[F1] [C_regulatory_limits]"), draft(prose="[F1] [F2] 20%")]
        result = await self.orchestrator.run(self.scope)
        self.assertEqual((result.status, result.origin), ("not_validated", "deterministic"))
        self.assertNotIn("20%", result.narrative[0].text)

    async def test_authored_paragraph_preserves_its_join_and_excludes_unverified_framing(self):
        self.provider.return_value = json.dumps({"paragraphs": [
            {"topic": "overview", "frame": "Pour situer ces résultats", "fact_ids": ["F1", "F2"],
             "syntax": "joint", "context": None},
            {"topic": "conclusion", "frame": "BAC rachète JPM en 2026", "fact_ids": ["F1"],
             "syntax": "separate", "context": "C_regulatory_limits"},
        ]})
        result = await self.orchestrator.run(self.scope)
        self.assertEqual(result.origin, "groq")
        first, second = result.narrative
        self.assertEqual(first.fact_ids, ["F1", "F2"])
        self.assertIn("Pour situer ces résultats,", first.text)
        self.assertIn(" et ", first.text)
        self.assertEqual(first.text.count("2025"), 1)
        self.assertIn("JPM dépasse BAC", first.text)
        self.assertNotIn("jPM", first.text)
        self.assertNotIn("rachète", second.text)
        self.assertNotIn("ratio", second.text)
        self.assertEqual(result.hypotheses, [])
        self.assertEqual(result.validation["status"], "passed")
        self.provider.assert_awaited_once()

    async def test_cache_includes_filters_data_model_and_language_and_can_regenerate(self):
        results = await asyncio.gather(*(self.orchestrator.run(self.scope) for _ in range(3)))
        self.assertEqual([item.cached for item in results], [False, True, True])
        self.assertEqual(self.provider.await_count, 1)
        self.assertEqual(self.orchestrator.collection.collect.await_count, 1)
        translated = await self.orchestrator.run(self.scope.model_copy(update={"language": "en"}))
        self.assertIn("2 bn USD", translated.insights[0].text)
        await self.orchestrator.run(self.scope.model_copy(update={"year": 2024}))
        with patch.dict("os.environ", {"GROQ_MODEL": "replacement-model"}):
            await self.orchestrator.run(self.scope)
        self.orchestrator.collection.collect.side_effect = None
        self.orchestrator.collection.collect.return_value = scoped_data("3000000000")
        changed = await self.orchestrator.run(self.scope)
        self.assertIn("3 Md USD", changed.insights[0].text)
        self.assertEqual(self.provider.await_count, 5)
        regenerated = await self.orchestrator.run(self.scope.model_copy(update={"regenerate": True}))
        self.assertFalse(regenerated.cached)
        self.assertEqual(self.provider.await_count, 6)

    async def test_missing_is_never_zero_and_no_llm_call_without_data(self):
        self.orchestrator.collection.collect.side_effect = None
        self.orchestrator.collection.collect.return_value = Collection(
            records=[Record("nim", "GS", "FY2025", None, "pct", "DEFINITION_A_VERIFIER")])
        result = await self.orchestrator.run(InsightsRequest(view="coverage", banks=["GS"], metrics=["nim"]))
        self.assertEqual((result.status, result.quality["missing"]), ("insufficient_data", 1))
        self.assertEqual(result.insights, [])
        self.provider.assert_not_awaited()

    async def test_no_groq_key_does_not_hide_zero_or_dashboard_data(self):
        with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
            result = await self.orchestrator.run(self.scope)
        self.assertEqual(result.reason, "groq_not_configured")
        self.assertTrue(any("à 0 Md USD" in item.text for item in result.insights))
        self.provider.assert_not_awaited()

    async def test_quota_backs_off_and_never_promotes_the_fallback(self):
        self.provider.side_effect = ProviderUnavailable("groq_rate_limit")
        for year in (2025, 2024):
            result = await self.orchestrator.run(self.scope.model_copy(update={"year": year}))
            self.assertEqual((result.status, result.origin, result.reason),
                             ("unavailable", "deterministic", "groq_rate_limit"))
        self.assertEqual(self.provider.await_count, 1)

    async def test_short_quota_delay_retries_once_and_is_not_counted_as_a_correction(self):
        self.provider.side_effect = [ProviderUnavailable("groq_rate_limit", 1), draft()]
        result = await self.orchestrator.run(self.scope)
        self.assertEqual((result.status, result.validation["attempts"]), ("validated", 2))
        self.assertFalse(result.validation["corrected"])
        self.assertTrue(any(event["status"] == "quota_wait" for event in result.trace))
        self.assertEqual(self.provider.await_count, 2)

    async def test_rejected_regeneration_preserves_matching_validated_export_cache(self):
        self.provider.side_effect = [draft(), draft("F99"), draft("F99")]
        self.assertEqual((await self.orchestrator.run(self.scope)).origin, "groq")
        refreshed = await self.orchestrator.run(self.scope.model_copy(update={"regenerate": True}))
        self.assertEqual(refreshed.status, "not_validated")
        exported = await self.orchestrator.run(self.scope)
        self.assertEqual(exported.origin, "groq")
        self.assertTrue(exported.cached)
        self.assertEqual(self.provider.await_count, 3)

    async def test_report_metric_is_selected_before_the_prompt_limit(self):
        data = scoped_data()
        data.comparisons.clear()
        data.records.append(Record("roa", "JPM", "FY2025", Decimal("1.2"), "pct", "published"))
        self.orchestrator.collection.collect.side_effect = None
        self.orchestrator.collection.collect.return_value = data
        with patch("duomind_insights.analysis.MAX_FACTS", 1):
            result = await self.orchestrator.run(self.scope, require_metrics=["net_income"])
        self.assertEqual((result.origin, result.insights[0].metric), ("groq", "net_income"))

    async def test_one_call_validates_a_separate_selection_for_each_eligible_chart(self):
        from dataclasses import replace
        base = scoped_data().records[-1]
        metrics = ["net_income", "total_assets", "total_liabilities", "total_revenue", "deposits"]
        self.orchestrator.collection.collect = AsyncMock(return_value=Collection(records=[
            replace(base, metric=metric) for metric in metrics]))
        async def choose(**kwargs):
            values = {row[1]:row[0] for row in kwargs["context"]["facts"]}
            self.assertEqual(set(kwargs["context"]["chart_metrics"]), set(metrics))
            return json.dumps({"paragraphs":[{"topic":"overview","frame":"","fact_ids":[values["net_income"]],
                "syntax":"separate","context":None}],"charts": values})
        self.provider.side_effect = choose
        scope = InsightsRequest(view="executive",banks=["JPM"],metrics=metrics)
        result = await self.orchestrator.run(scope)
        self.assertEqual(set(result.chart_narratives), set(metrics))
        for metric, paragraphs in result.chart_narratives.items():
            for paragraph in paragraphs:
                self.assertTrue(all(any(i.fact_id==key and i.metric==metric and i.sources for i in result.insights)
                                    for key in paragraph.fact_ids))
        self.assertTrue((await self.orchestrator.run(scope)).cached)
        self.provider.assert_awaited_once()

    async def test_model_failover_validates_with_real_model_label_and_cache(self):
        self.provider.side_effect = [ProviderUnavailable("groq_model_unavailable"), draft()]
        with patch.dict("os.environ", {"GROQ_FALLBACK_MODEL": "backup-model"}):
            result = await self.orchestrator.run(self.scope)
            cached = await self.orchestrator.run(self.scope)
        self.assertEqual((result.status, result.model, cached.cached), ("validated", "backup-model", True))
        self.assertEqual([call.kwargs["model"] for call in self.provider.await_args_list], ["test-model", "backup-model"])

    async def test_foreign_chart_fact_is_rejected_even_with_valid_executive_text(self):
        self.provider.return_value = json.dumps({"paragraphs": [{"topic":"overview","frame":"",
            "fact_ids":["F1"],"syntax":"separate","context":None}],"charts":{"roe":"F1"}})
        result = await self.orchestrator.run(self.scope)
        self.assertEqual((result.origin, result.reason), ("deterministic", "validation_failed"))
        self.assertFalse(result.chart_narratives)

    async def test_sdk_nested_json_failure_is_repairable_and_not_model_outage(self):
        client_type = groq.AsyncGroq
        transport = httpx.MockTransport(lambda _: httpx.Response(400, json={"error": {
            "code":"json_validate_failed", "message":"schema mismatch"}}))
        from duomind_insights.orchestrator import InvalidDraft
        with patch("duomind_insights.orchestrator.groq.AsyncGroq",
                   side_effect=lambda **kw: client_type(**kw,http_client=httpx.AsyncClient(transport=transport))):
            with self.assertRaises(InvalidDraft):
                await AIInsightsAgent().generate(key="test-only",model="test-model",context={})

    async def test_financial_briefing_schema_matches_chartless_prompt(self):
        original = groq.AsyncGroq

        def reply(request):
            body = json.loads(request.content)
            schema = body["response_format"]["json_schema"]["schema"]
            self.assertEqual(set(schema["properties"]), {"paragraphs"})
            self.assertEqual(schema["required"], ["paragraphs"])
            self.assertIn("only paragraphs", body["messages"][0]["content"])
            fields = schema["$defs"]["AuthoredParagraph"]["properties"]
            self.assertEqual(fields["fact_id"]["enum"], ["F1"])
            self.assertNotIn("fact_ids", fields)
            return httpx.Response(200, json={"id": "test", "object": "chat.completion", "created": 0,
                "model": "openai/gpt-oss-20b", "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": '{"paragraphs":[{"fact_id":"F1"}]}'}}]})

        with patch("duomind_insights.orchestrator.groq.AsyncGroq", side_effect=lambda **kw: original(
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)), **kw)):
            raw = await AIInsightsAgent().generate(key="test-only", model="openai/gpt-oss-20b",
                context={"chart_metrics": [], "approved_context": {}, "facts": [["F1", "net_income"]]})
            self.assertEqual(json.loads(raw)["paragraphs"], [{"fact_ids": ["F1"]}])

    async def test_required_metrics_are_constrained_separately_in_groq_schema(self):
        original = groq.AsyncGroq
        facts = [["F1","roe","gap"],["F2","net_income","gap"],["F3","roe","trend"]]
        ctx = {"facts": facts, "approved_context": {}, "chart_metrics": [], "required_metrics": ["roe", "net_income"]}

        def reply(request):
            fields = json.loads(request.content)["response_format"]["json_schema"]["schema"]["properties"]
            self.assertEqual(fields["selections"]["properties"]["net_income"]["enum"], ["F2"])
            self.assertEqual(fields["change"]["enum"], ["F3"])
            chosen = {"lead": "net_income", "selections": {"roe": "F1", "net_income": "F2"}, "change": "F3"}
            return httpx.Response(200, json={"id": "test", "object": "chat.completion", "created": 0,
                "model": "openai/gpt-oss-20b", "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(chosen)}}]})

        with patch("duomind_insights.orchestrator.groq.AsyncGroq", side_effect=lambda **kw: original(
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)), **kw)):
            raw = await AIInsightsAgent().generate(key="test-only", model="openai/gpt-oss-20b", context=ctx)
        self.assertEqual([p["fact_ids"] for p in json.loads(raw)["paragraphs"]], [["F2"], ["F1"], ["F3"]])

    async def test_complex_assistant_resolves_narrative_references_in_both_modes(self):
        from duomind_assistant import AssistantRequest, ask
        from duomind_insights.assistant import orchestrator
        from evaluate_stage52 import QUESTION

        async def selected(**kwargs):
            ctx = kwargs["context"]
            ids = [choices[0] for choices in ctx["coverage_slots"].values()]
            return json.dumps({"paragraphs": [
                {"topic": "overview" if i == 0 else "comparison", "fact_ids": [key],
                 "syntax": "separate", "frame": "", "context": None}
                for i, key in enumerate(ids)]})

        for available in (False, True):
            with self.subTest(model_available=available), patch.dict("os.environ", {"GROQ_API_KEY": "test-only" if available else ""}), patch.object(
                    orchestrator.provider, "generate", side_effect=selected):
                answer = await ask(AssistantRequest(question=QUESTION, language="fr"))
                summary = answer["synthesis"]
                self.assertEqual(summary["briefing"]["origin"], "groq" if available else "deterministic")
                paragraphs = summary["narrative"]["fr"]
                self.assertEqual(len(paragraphs), 4)
                linked = {ref for p in paragraphs for ref in p["references"]}
                known = {"A1-" + row["id"] for row in answer["results"][0]["data"]["evidence"]}
                self.assertTrue(linked and linked <= known)
                if not available:
                    self.assertTrue(any("Entre " in p["text"] for p in paragraphs))

    async def test_official_sdk_transport_and_error_classification(self):
        client_type = groq.AsyncGroq
        observed = []
        for status, reason in [(200, None), (429, "groq_rate_limit"), (401, "groq_authentication"),
                               (503, "groq_unavailable"), (0, "groq_timeout"), (-1, "groq_network")]:
            def handle(request):
                observed.append(str(request.url))
                self.assertEqual(request.headers["Authorization"], "Bearer test-only")
                self.assertEqual(json.loads(request.content)["response_format"]["type"], "json_object")
                if status == 0:
                    raise httpx.ReadTimeout("timeout", request=request)
                if status == -1:
                    raise httpx.ConnectError("offline", request=request)
                if status != 200:
                    return httpx.Response(status, json={"error": {"message": "test error"}})
                return httpx.Response(200, json={
                    "id": "test", "object": "chat.completion", "model": "test-model", "created": 0,
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": draft()}}],
                })
            transport = httpx.MockTransport(handle)
            with patch("duomind_insights.orchestrator.groq.AsyncGroq",
                       side_effect=lambda **kw: client_type(http_client=httpx.AsyncClient(transport=transport), **kw)):
                if reason is None:
                    self.assertEqual(await AIInsightsAgent().generate(key="test-only", model="test-model", context={}), draft())
                else:
                    with self.assertRaises(ProviderUnavailable) as error:
                        await AIInsightsAgent().generate(key="test-only", model="test-model", context={})
                    self.assertEqual(error.exception.reason, reason)
        self.assertEqual(observed, ["https://api.groq.com/openai/v1/chat/completions"] * 6)


class TestInsightsEndpoint(unittest.TestCase):
    def test_validation_errors_do_not_echo_request_values(self):
        marker = "PRIVATE_VALUE_FOR_VALIDATION_TEST"
        with TestClient(app) as client:
            request = client.post("/api/insights/financial", json={
                "view": "snapshot", "banks": ["JPM", "BAC"], "year": marker, marker: marker,
            })
        self.assertEqual(request.status_code, 422)
        self.assertNotIn(marker, request.text)

    def test_copied_audit_path_resolves_under_the_current_backend(self):
        root = Path(__file__).resolve().parents[1]
        saved = r"Z:\old-project\backend\.cache\sec_filings_catalogue\report.html"
        self.assertEqual(local_audit_path(saved, root), root / ".cache" / "sec_filings_catalogue" / "report.html")
        self.assertIsNone(local_audit_path(r"Z:\old-project\report.html", root))
        self.assertIsNone(local_audit_path(r"..\other-project\report.html", root))

    def test_scope_rejects_client_values_and_ambiguous_filters(self):
        scopes = [
            {"view": "snapshot", "banks": ["JPM", "BAC"], "values": [123]},
            {"view": "analyst", "banks": ["JPM", "JPM"]},
            {"view": "annual_history", "banks": ["JPM", "BAC"], "start_year": 2025, "end_year": 2020},
            {"view": "analyst", "banks": ["MS"], "periods": ["FY2025", "Q1 2025"]},
        ]
        with TestClient(app) as client:
            for scope in scopes:
                self.assertEqual(client.post("/api/insights/financial", json=scope).status_code, 422)

    def test_published_ratio_without_configuration_uses_actual_sec_reference(self):
        with patch.dict("os.environ", {"GROQ_API_KEY": ""}), TestClient(app) as client:
            result = client.post("/api/insights/financial", json={
                "view": "coverage", "banks": ["JPM", "GS"], "year": 2025, "metrics": ["nim"],
            })
        self.assertEqual(result.status_code, 200)
        body = result.json()
        self.assertEqual((body["origin"], body["reason"]), ("deterministic", "groq_not_configured"))
        self.assertTrue(body["quality"]["comparisons_restricted"])
        self.assertTrue(body["insights"][0]["sources"])
