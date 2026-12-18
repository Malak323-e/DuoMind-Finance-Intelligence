"""Contrats HTTP des parcours Research et Analyst, sans réseau ni données inventées."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from test_grounded_pipeline import evidence, output, FakeModel


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_registered_routes(self):
        self.assertEqual(self.client.get('/api/health').json()['status'], 'healthy')
        paths = self.client.get('/openapi.json').json()['paths']
        for path in ('/api/research/ask', '/api/research/agents/ask', '/api/analyst/ask'):
            self.assertIn(path, paths)

    def test_local_frontend_origins_are_allowed(self):
        for origin in ('http://localhost:3000', 'http://127.0.0.1:3000'):
            response = self.client.options('/api/analyst/ask', headers={
                'Origin': origin, 'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'content-type',
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers.get('access-control-allow-origin'), origin)

    def test_research_rejects_bad_bank_and_period(self):
        for payload in ({'question': 'Question SEC', 'bank': 'INVALID'},
                        {'question': 'Question SEC', 'year': 2019}):
            self.assertEqual(self.client.post('/api/research/ask', json=payload).status_code, 422)

    def test_research_without_evidence_returns_no_answered_claim(self):
        with patch('duomind_research.grounded_pipeline.RetrievalAgent.retrieve', return_value=[]):
            response = self.client.post('/api/research/ask', json={'question': 'Question SEC'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'no_evidence')
        self.assertFalse(response.json()['verification']['passed'])

    def test_analyst_rejects_unsupported_bank_before_extraction(self):
        response = self.client.post('/api/analyst/ask', json={'question': 'Total assets', 'bank': 'INVALID'})
        self.assertEqual(response.status_code, 422)

    def test_documentary_and_agentic_http_routes_are_distinct(self):
        payload = {'question': 'JPM net interest income for 2025', 'bank': 'JPM', 'year': 2025}
        model = FakeModel([output()])
        with patch('duomind_research.grounded_pipeline.RetrievalAgent.retrieve', return_value=[evidence()]), \
             patch('duomind_research.grounded_pipeline.StructuredOllamaClient', return_value=model):
            rag = self.client.post('/api/research/ask', json=payload).json()
            self.assertEqual(model.calls, 0)
            self.assertEqual(rag['status'], 'documentary_retrieval')
            agent = self.client.post('/api/research/agents/ask', json=payload).json()
        self.assertEqual(model.calls, 1)
        self.assertEqual(agent['execution_mode'], 'agentic')
        self.assertTrue(agent['verification']['passed'])

    def test_legacy_regulatory_route_blocks_unproven_differences(self):
        response = self.client.get('/api/finance/regulatory?bank_a=JPM&bank_b=BAC&year=2025')
        self.assertEqual(response.status_code, 200)
        for row in response.json()['comparison']:
            if row['status'] == 'available':
                self.assertIsNone(row['difference_pp'])
                self.assertFalse(row['comparability']['allowed'])
                self.assertIsNotNone(row['bank_a']['value_pct'])
                self.assertIsNotNone(row['bank_b']['value_pct'])

    def test_legacy_pilot_does_not_expose_unproven_gap(self):
        response = self.client.get('/api/indicators/nim-cet1?bank=WFC&year=2021')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['items'])
        for row in body['items']:
            self.assertIsNone(row['comparison']['difference_pp'])


if __name__ == '__main__':
    unittest.main()
