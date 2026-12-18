"""Comparabilité documentée : données synthétiques, jamais des chiffres SEC."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from duomind_analyst.comparability import evaluate
from duomind_analyst.engine import AnalystEngine
from duomind_analyst.sources import RatiosReference
from synthetic import make_backend


def fixture(root, ticker, metric='cet1', **overrides):
    folder = root / '.cache' / 'sec_filings_catalogue'
    folder.mkdir(parents=True, exist_ok=True)
    name = f'{ticker}_comparison_test.html'
    quote = f'TEST ONLY {ticker} consolidated annual ratio methodology.'
    raw = f'<html><body>{quote}</body></html>'.encode()
    (folder / name).write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    profile = {'reviewed': True, 'ticker': ticker, 'metric': metric, 'period': 'FY2025',
               'scope': 'consolidated', 'period_basis': 'annual', 'definition': 'test_definition',
               'methodology': 'test_method', 'source_document': name, 'source_sha256': digest,
               'source_location': 'test table 1', 'evidence_excerpt': quote}
    profile.update({'approach': 'standardized'} if metric == 'cet1' else {'fte': 'fte', 'managed': 'reported'})
    profile.update(overrides)
    return {'bank': ticker, 'year': 2025, 'metric': metric.upper(), 'value_pct': 12,
            'status': 'SOURCE_REVUE_MANUELLEMENT', 'integrity_snapshot_ok': True,
            'source': {'document': name, 'sha256': digest}, 'comparison_basis': profile}


class ComparabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_backend(Path(self.tmp.name))

    def answer(self, rows, metric='CET1'):
        engine = AnalystEngine(self.root)
        engine.ratios = RatiosReference(self.root, loader=lambda: rows)
        return engine.answer(f'Compare {metric} de JPM et BAC en 2025')

    def test_compatible_requires_and_returns_evidence(self):
        for metric in ('cet1', 'nim'):
            with self.subTest(metric=metric):
                out = self.answer([fixture(self.root, 'JPM', metric), fixture(self.root, 'BAC', metric)], metric.upper())
                self.assertTrue(out['comparability'][0]['allowed'])
                self.assertEqual(len(out['comparability'][0]['evidence']), 2)
                self.assertEqual(len(out['comparisons']), 1)
                self.assertEqual(len(out['charts']), 1)

    def test_incompatible_approach_and_fte_block(self):
        for metric, mismatch in (('cet1', {'approach': 'advanced'}), ('nim', {'fte': 'non_fte'}),
                                 ('nim', {'managed': 'managed'})):
            with self.subTest(metric=metric, mismatch=mismatch):
                out = self.answer([fixture(self.root, 'JPM', metric), fixture(self.root, 'BAC', metric, **mismatch)], metric.upper())
                self.assertFalse(out['comparability'][0]['allowed'])
                self.assertIsNot(out['verification']['passed'], True)
                self.assertEqual(out['comparisons'], [])
                self.assertEqual(out['charts'], [])
                self.assertNotIn('Classement', out['narrative'])
                self.assertEqual(len(out['results'][0]['cells']), 2)

    def test_ambiguous_or_unproven_source_blocks(self):
        row = fixture(self.root, 'BAC', approach='unknown')
        out = self.answer([fixture(self.root, 'JPM'), row])
        self.assertFalse(out['comparability'][0]['allowed'])
        row = fixture(self.root, 'BAC')
        row['comparison_basis']['evidence_excerpt'] = 'TEST ONLY quote absent from the source.'
        out = self.answer([fixture(self.root, 'JPM'), row])
        self.assertFalse(out['comparability'][0]['allowed'])

    def test_missing_value_blocks_and_preserves_available_value(self):
        out = self.answer([fixture(self.root, 'JPM')])
        self.assertFalse(out['comparability'][0]['allowed'])
        self.assertEqual(out['comparisons'], [])
        self.assertEqual([c['status'] for c in out['results'][0]['cells']], ['ok', 'missing'])

    def test_wrong_entity_or_period_blocks(self):
        for mismatch in ({'scope': 'subsidiary'}, {'ticker': 'JPM'}, {'period': 'FY2024'}):
            bac = fixture(self.root, 'BAC')
            bac['comparison_basis'].update(mismatch)
            out = self.answer([fixture(self.root, 'JPM'), bac])
            self.assertFalse(out['comparability'][0]['allowed'])

    def test_incompatible_temporal_method_blocks_changes_and_chart(self):
        first = fixture(self.root, 'JPM', 'nim', fte='non_fte')
        first['year'] = 2024
        first['comparison_basis']['period'] = 'FY2024'
        second = fixture(self.root, 'JPM', 'nim', fte='fte')
        engine = AnalystEngine(self.root)
        engine.ratios = RatiosReference(self.root, loader=lambda: [first, second])
        out = engine.answer('Evolution NIM de JPM de 2024 a 2025')
        self.assertFalse(out['comparability'][0]['allowed'])
        self.assertEqual(out['trends'], [])
        self.assertEqual(out['charts'], [])
        self.assertNotIn('Variation', out['narrative'])
        self.assertEqual(len(out['results'][0]['cells']), 2)

    def test_comparison_does_not_accept_unit_and_year_alone(self):
        self.assertFalse(evaluate('cet1', [{'status': 'ok', 'period': 'FY2025'},
                                           {'status': 'ok', 'period': 'FY2025'}])['allowed'])
