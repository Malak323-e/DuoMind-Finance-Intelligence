"""Offline tests: synthetic excerpts, no official financial figures or SEC claims."""
import json
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

from duomind_research.agents import Evidence
from duomind_research.grounded_pipeline import (
    AnalysisOut, Claim, ClaimVerifier, ResearchOrchestrator,
    StructuredOllamaClient, TruncatedOutput,
)

QUOTE = 'TEST ONLY JPMorgan 2025 net interest income: 12 million dollars; source synthetic.'


def evidence(source_id='S1', quote=QUOTE, bank='JPM', year=2025):
    return Evidence(source_id=source_id, bank=bank, year=year,
                    document='TEST_ONLY.html', accession_number='synthetic',
                    official_url=None, sha256='0' * 64, doc_type='TEST',
                    chunk_id=1, excerpt=quote)


class FakeModel:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = 0
        self.prompts = []

    def ask_structured(self, system, user):
        self.calls += 1
        self.prompts.append(user)
        value = self.contents.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class FakeRetriever:
    def __init__(self, ev):
        self.ev = ev

    def retrieve(self, db_path, question, plan):
        return self.ev


def output(text='Le net interest income pour 2025 est 12 million dollars.',
           quote=QUOTE, source='S1', insufficient=False):
    return json.dumps({
        'claims': [{'evidence_quote': quote, 'text': text, 'source_id': source}],
        'insufficient_evidence': insufficient,
    })


class GroundedTests(unittest.TestCase):
    def test_quote_verbatim_and_number(self):
        good = Claim(evidence_quote=QUOTE, text='Le net interest income pour 2025 est 12 million dollars.', source_id='S1')
        ok, reason = ClaimVerifier().check(good, [evidence()], 'JPM net interest income', 'JPM', 2025)
        self.assertTrue(ok, reason)

    def test_quote_from_different_source_rejected(self):
        claim = Claim(evidence_quote=QUOTE, text='Le net interest income est 12 million dollars.', source_id='S2')
        ok, reason = ClaimVerifier().check(claim,
            [evidence('S1'), evidence('S2', 'TEST ONLY Other loan products 12 million dollars.')],
            'net interest income', 'JPM', 2025)
        self.assertFalse(ok)
        self.assertEqual(reason, 'QUOTE_NOT_VERBATIM_IN_SEC_CHUNK')

    def test_unknown_source_rejected(self):
        claim = Claim(evidence_quote=QUOTE, text='Le net interest income est 12 million dollars.', source_id='S9')
        ok, reason = ClaimVerifier().check(claim, [evidence()], 'net interest income', 'JPM', 2025)
        self.assertEqual(reason, 'UNKNOWN_SOURCE_ID')

    def test_invented_amount_rejected(self):
        claim = Claim(evidence_quote=QUOTE, text='Le net interest income est 99 million dollars.', source_id='S1')
        ok, reason = ClaimVerifier().check(claim, [evidence()], 'net interest income', 'JPM', 2025)
        self.assertEqual(reason, 'NUMBER_NOT_IN_CITED_QUOTE')

    def test_invented_unit_rejected(self):
        claim = Claim(evidence_quote=QUOTE, text='Le net interest income est 12 milliards de dollars.', source_id='S1')
        ok, reason = ClaimVerifier().check(claim, [evidence()], 'net interest income', 'JPM', 2025)
        self.assertEqual(reason, 'AMOUNT_UNIT_NOT_IN_QUOTE')

    def test_wrong_concept_rejected(self):
        claim = Claim(evidence_quote='TEST ONLY Other loan products 12 million dollars.',
                      text='Le net interest income est 12 million dollars.', source_id='S1')
        ok, reason = ClaimVerifier().check(claim,
            [evidence('S1', 'TEST ONLY Other loan products 12 million dollars.')],
            'net interest income', 'JPM', 2025)
        self.assertEqual(reason, 'REQUESTED_CONCEPT_NOT_IN_QUOTE')

    def test_valid_structured_orchestrator(self):
        model = FakeModel([output()])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'generated_grounded_checks_passed')
        self.assertTrue(result['verification']['passed'])
        self.assertIn('[SEC:S1]', result['answer'])
        self.assertEqual(model.calls, 1)
        self.assertNotIn('CriticAgent', str(result['agent_trace']))

    def test_invalid_json_retries_once(self):
        model = FakeModel(['{"claims": [}', output()])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(model.calls, 2)
        self.assertTrue(result['verification']['passed'])

    def test_invalid_twice_falls_back(self):
        model = FakeModel(['invalid', 'bad'])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'extractive_fallback')
        self.assertFalse(result['verification']['passed'])
        self.assertEqual(model.calls, 2)

    def test_rejection_reason_is_preserved_per_attempt(self):
        bad = output(text='Net interest income 2025: 99 million dollars.')
        engine = ResearchOrchestrator(Path('test.db'), model=FakeModel([bad, output()]))
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        steps = [x for x in result['agent_trace'] if x['agent'] == 'VerificationAgent']
        self.assertEqual(steps[0]['status'], 'rejected')
        self.assertTrue(steps[0]['rejected_claims'])
        self.assertEqual(steps[1]['status'], 'passed')

    def test_display_rejection_reason_reaches_reflection_and_exact_span_is_returned(self):
        quote = "Credit risk can cause measurable losses in stressed conditions."
        source = "Withheld fragment. " + quote + " Further material."
        draft = "In its 2025 filing, JPM discusses credit risk."
        model = FakeModel([output(text=draft, quote=quote[:-1]), output(text=draft, quote=quote.lower())])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence(quote=source)])
        result = engine.answer('JPM credit risk in 2025', 'JPM', 2025)
        self.assertIn('NO_COMPLETE_VERBATIM_SENTENCE', model.prompts[1])
        self.assertIn('S1', model.prompts[1])
        claim, = result['claims']
        self.assertEqual(claim['evidence_quote'], quote)
        self.assertEqual(source[claim['quote_start']:claim['quote_end']], quote)

    def test_sentence_selector_rejects_unknown_id_then_verifies_original_quote(self):
        quote = 'Credit risk is monitored through exposure limits for individual borrowers.'
        source = 'One incomplete previous fragment. ' + quote + ' An unfinished last'

        class Selector:
            prompts = []

            def ask_structured(self, system, user, *, schema):
                self.prompts.append(user)
                ids = schema['properties']['sentence_ids']['items']['enum']
                self.id = ids[0]
                choice = 'S9-P1' if len(self.prompts) == 1 else self.id
                return json.dumps({'sentence_ids': [choice]})

        model = Selector()
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence(quote=source)])
        result = engine.answer('JPM credit risk in 2025', 'JPM', 2025, rank_passages=True)
        self.assertIn('UNKNOWN_SENTENCE_ID', model.prompts[1])
        self.assertIn('S9-P1', model.prompts[1])
        self.assertEqual(result['status'], 'generated_grounded_checks_passed')
        claim, = result['claims']
        self.assertEqual(claim['sentence_id'], model.id)
        self.assertEqual(source[claim['quote_start']:claim['quote_end']], quote)
        self.assertTrue(result['verification']['passed'])

    def test_sentence_selector_respects_insufficiency_and_keeps_fallback(self):
        class Selector:
            def ask_structured(self, system, user, *, schema):
                return '{"sentence_ids": []}'

        engine = ResearchOrchestrator(Path('test.db'), model=Selector())
        engine.retriever = FakeRetriever([evidence(quote='Prior fragment. Credit risk is monitored through exposure limits for individual borrowers.')])
        result = engine.answer('JPM credit risk in 2025', 'JPM', 2025, rank_passages=True)
        self.assertEqual(result['status'], 'extractive_fallback')
        self.assertEqual(result['claims'], [])
        self.assertEqual(result['verification']['reason'], 'MODEL_REPORTED_INSUFFICIENT_EVIDENCE')

    def test_reported_income_value_does_not_establish_a_cause(self):
        quote = 'Prior fragment. Net income was $19.7 billion for 2025, compared with $19.1 billion in 2024.'
        model = FakeModel([])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence(quote=quote)])
        result = engine.answer('Why did net income change in 2025?', 'JPM', 2025, rank_passages=True)
        self.assertEqual(result['status'], 'extractive_fallback')
        self.assertEqual(result['verification']['reason'], 'NO_EXPLICIT_INCOME_DRIVER')
        self.assertIn('$19.7 billion', result['answer'])
        self.assertEqual(model.calls, 0)

    def test_truncation_never_retried(self):
        model = FakeModel([TruncatedOutput('truncated')])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'extractive_fallback')
        self.assertEqual(result['verification']['reason'], 'TRUNCATED_OUTPUT')
        self.assertEqual(model.calls, 1)

    def test_partial_claims_keep_only_supported(self):
        claims = [
            {'evidence_quote': QUOTE, 'text': 'Net interest income 2025: 12 million dollars.', 'source_id': 'S1'},
            {'evidence_quote': QUOTE, 'text': 'Net interest income 2025: 99 million dollars.', 'source_id': 'S1'},
        ]
        model = FakeModel([json.dumps({'claims': claims, 'insufficient_evidence': False})])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'generated_grounded_checks_passed')
        self.assertTrue(result['verification']['partial'])
        self.assertEqual(len(result['claims']), 1)
        self.assertNotIn('99', result['answer'])

    def test_generated_paraphrase_is_not_presented_as_verified_fact(self):
        model = FakeModel([output(text='Net interest income 2025: 12 million dollars, a great result.')])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'generated_grounded_checks_passed')
        self.assertIn(QUOTE, result['answer'])
        self.assertNotIn('great result', result['answer'])
        self.assertEqual(result['claims'][0]['text'], QUOTE)

    def test_normalized_quote_displays_original_source(self):
        model = FakeModel([output(quote=QUOTE.lower())])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'generated_grounded_checks_passed')
        self.assertEqual(result['claims'][0]['text'], QUOTE)

    def test_adapter_sends_schema_to_local_ollama(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *a): return None
            def read(self, n):
                return json.dumps({'message': {'content': output()}, 'done_reason': 'stop'}).encode()
        def open_request(request, timeout):
            self.assertEqual(request.full_url, 'http://127.0.0.1:11434/api/chat')
            body = json.loads(request.data)
            self.assertIn('format', body)
            self.assertIn('claims', body['format']['properties'])
            self.assertEqual(body['stream'], False)
            return FakeResponse()
        with patch('urllib.request.urlopen', open_request):
            result = StructuredOllamaClient().ask_structured('system', 'question')
            self.assertEqual(AnalysisOut.model_validate_json(result).claims[0].source_id, 'S1')

    def test_adapter_truncation_is_rejected(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *a): return None
            def read(self, n):
                return b'{"message":{"content":"{}"},"done_reason":"length"}'
        with patch('urllib.request.urlopen', return_value=FakeResponse()):
            with self.assertRaises(TruncatedOutput):
                StructuredOllamaClient().ask_structured('system', 'question')

    def test_agentic_socket_timeout_preserves_documentary_sources(self):
        engine = ResearchOrchestrator(Path("test.db"), model_timeout=18)
        engine.retriever = FakeRetriever([evidence()])
        with patch("urllib.request.urlopen", side_effect=TimeoutError) as send:
            result = engine.answer("JPM financial notes in 2025", "JPM", 2025)
        self.assertEqual(send.call_args.kwargs["timeout"], 18)
        self.assertEqual(result["status"], "extractive_fallback")
        self.assertEqual(result["verification"]["reason"], "LLM_UNAVAILABLE")
        self.assertTrue(result["sources"])
        self.assertEqual(result["claims"], [])

    def test_wrong_period_rejected(self):
        claim = Claim(evidence_quote=QUOTE, text='Net interest income in 2024 was 12 million dollars.', source_id='S1')
        ok, reason = ClaimVerifier().check(claim, [evidence()], 'net interest income', 'JPM', 2025)
        self.assertEqual(reason, 'PERIOD_NOT_IN_QUOTE')

    def test_no_evidence(self):
        engine = ResearchOrchestrator(Path('test.db'), model=FakeModel([]))
        engine.retriever = FakeRetriever([])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025)
        self.assertEqual(result['status'], 'no_evidence')

    def test_documentary_mode_never_invokes_model_or_claim_verifier(self):
        model = FakeModel([])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        with patch.object(engine.verifier, 'verify', side_effect=AssertionError('unexpected verifier')):
            result = engine.answer('JPM net interest income for 2025', 'JPM', 2025, multi_agent=False)
        self.assertEqual(model.calls, 0)
        self.assertEqual(result['status'], 'documentary_retrieval')
        self.assertIsNone(result['verification']['passed'])
        self.assertEqual(result['claims'], [])
        self.assertEqual([step['agent'] for step in result['agent_trace']], ['PlannerAgent', 'RetrievalAgent'])

    def test_agentic_mode_calls_model_and_verifier(self):
        model = FakeModel([output()])
        engine = ResearchOrchestrator(Path('test.db'), model=model)
        engine.retriever = FakeRetriever([evidence()])
        result = engine.answer('JPM net interest income for 2025', 'JPM', 2025, multi_agent=True)
        self.assertEqual(model.calls, 1)
        self.assertEqual(result['execution_mode'], 'agentic')
        self.assertTrue(result['verification']['passed'])
        self.assertTrue(any(step['agent'] == 'VerificationAgent' for step in result['agent_trace']))


if __name__ == '__main__':
    unittest.main()
