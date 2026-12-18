"""Read-only regression tests with examples from the user's displayed SEC excerpt.
The sample is NOT a substitute for verifying local original SEC documents.
"""
import tempfile
import unittest
from pathlib import Path

from duomind_research.agents import Evidence
from duomind_research.table_evidence import find_nii_fact, factual_text
from duomind_research.grounded_pipeline import (
    ResearchOrchestrator, AnalysisOut, Claim, ClaimVerifier
)

TABLE = (
    'The revenue trends of the Firm. Year ended December 31, '
    '(in millions, except rates) 2025 2024 2023 '
    'Net interest income â reported (a) $ 95,443 $ 92,583 $ 89,267 '
    'Fully taxable-equivalent adjustments 425 477 480 '
    'Net interest income â managed basis $ 95,868 $ 93,060 $ 89,747 '
    'Less: Markets net interest income (b) 3,277 641 (294).'
)
FORECAST = ('Full-year 2026 Management expects net interest income to be '
            'approximately $103 billion and net interest income excluding Markets '
            'approximately $95 billion. JPMorgan 2025 Form 10-K.')
QUESTION = 'Explain JPMorgan net interest income in 2025 using SEC sources.'


def source(text=TABLE, source_id='S1', bank='JPM', year=2025, doc_type='10-K'):
    return Evidence(source_id, bank, year, f'{bank}_{year}.html', '0000000000-00-000000',
                    'https://www.sec.gov/Archives/edgar/data/example', 'a'*64,
                    doc_type, 164, text)


class TableEvidenceTests(unittest.TestCase):
    def test_2025_reported_uses_correct_column(self):
        fact = find_nii_fact([source()], 'JPM', 2025, QUESTION)
        self.assertIsNotNone(fact)
        self.assertEqual(str(fact.value_millions_usd), '95443')
        self.assertEqual(fact.basis, 'reported')
        self.assertTrue(fact.quote in TABLE)
        self.assertIn('(in millions, except rates)', fact.quote)

    def test_managed_different_not_silently_substituted(self):
        fact = find_nii_fact([source()], 'JPM', 2025,
                             'What was managed basis net interest income in 2025?')
        self.assertIsNotNone(fact)
        self.assertEqual(str(fact.value_millions_usd), '95868')
        self.assertIn('managed basis', fact.quote)

    def test_both_bases_requires_explicit_comparison(self):
        self.assertIsNone(find_nii_fact([source()], 'JPM', 2025,
                          'Compare reported and managed net interest income in 2025'))

    def test_forecast_is_not_an_annual_result(self):
        self.assertIsNone(find_nii_fact([source(FORECAST)], 'JPM', 2025, QUESTION))

    def test_missing_unit_cannot_be_used(self):
        no_unit = TABLE.replace('(in millions, except rates)', '(USD)')
        self.assertIsNone(find_nii_fact([source(no_unit)], 'JPM', 2025, QUESTION))

    def test_missing_header_cannot_be_used(self):
        self.assertIsNone(find_nii_fact([source(TABLE.split('Net interest income')[1])],
                                         'JPM', 2025, QUESTION))

    def test_no_cross_bank_or_period(self):
        self.assertIsNone(find_nii_fact([source(bank='BAC')], 'JPM', 2025, QUESTION))
        self.assertIsNone(find_nii_fact([source(year=2024)], 'JPM', 2025, QUESTION))
        self.assertIsNone(find_nii_fact([source()], 'JPM', 2025,
                                         'Compare NII 2025 vs 2024'))

    def test_reported_and_managed_quote_validate_as_literal(self):
        ev = source()
        fact = find_nii_fact([ev], 'JPM', 2025, QUESTION)
        claim = Claim(evidence_quote=fact.quote, text=factual_text(fact), source_id='S1')
        accepted, verification = ClaimVerifier().verify(
            AnalysisOut(claims=[claim]), [ev], QUESTION, 'JPM', 2025)
        self.assertTrue(verification['passed'])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0].source_id, 'S1')

    def test_conflicting_source_rows_do_not_select_a_maximum(self):
        bad = TABLE.replace('$ 95,443', '$ 99,443')
        self.assertIsNone(find_nii_fact([source(), source(bad, 'S2')],
                                         'JPM', 2025, QUESTION))

    def test_deterministic_fact_survives_llm_unavailable(self):
        ev = source()
        class UnavailableModel:
            def ask_structured(self, *_args):
                raise RuntimeError('test model unavailable')
        orchestrator = ResearchOrchestrator(Path('not_a_real_index.sqlite3'), model=UnavailableModel())
        orchestrator.retriever.retrieve = lambda _db, _q, _p: [ev]
        result = orchestrator.answer(QUESTION, 'JPM', 2025, multi_agent=True)
        self.assertEqual(result['status'], 'documentary_table_fact_checked')
        self.assertTrue(result['verification']['passed'])
        self.assertIn('95,443', result['answer'])
        self.assertIn('[SEC:S1]', result['answer'])
        self.assertFalse(result['verification']['independently_certified'])
        self.assertTrue(any(t['agent'] == 'AnalystAgent' and t['status'] == 'unavailable' for t in result['agent_trace']))

    def test_unrelated_retrieval_does_not_insert_facts(self):
        ev = source(FORECAST)
        orchestrator = ResearchOrchestrator(Path('not_a_real_index.sqlite3'), model=object())
        orchestrator.retriever.retrieve = lambda _db, _q, _p: [ev]
        orchestrator.analyst.generate = lambda *_args: AnalysisOut(insufficient_evidence=True)
        result = orchestrator.answer(QUESTION, 'JPM', 2025)
        self.assertEqual(result['status'], 'extractive_fallback')
        self.assertFalse(result['verification']['passed'])


if __name__ == '__main__':
    unittest.main()
