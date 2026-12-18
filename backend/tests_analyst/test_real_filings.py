"""Tests sur les VRAIS rapports du cache local (ignorés si le cache ou le module RAG est absent)."""
import sqlite3
import unittest
from decimal import Decimal
from pathlib import Path

from duomind_analyst.catalog import METRICS
from duomind_analyst.engine import AnalystEngine
from duomind_analyst.sources import LocalXbrlSource, Unavailable
from duomind_analyst.wfc_balance import read_balance

ROOT = Path(__file__).resolve().parents[1]
HAVE_CACHE = (ROOT / ".cache" / "sec_filings_catalogue").is_dir() and any(
    (ROOT / ".cache" / "sec_filings_catalogue").glob("JPM_2025_*.html"))


@unittest.skipUnless(HAVE_CACHE, "cache SEC local absent")
class RealFilingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.local = LocalXbrlSource(ROOT, ROOT / ".cache" / "duomind_xbrl")

    def test_balance_sheet_identity_for_every_readable_filing(self):
        checked = 0
        for ticker in ("JPM", "BAC", "C", "GS", "MS", "WFC"):
            for fy in range(2020, 2026):
                try:
                    a = self.local.annual(ticker, fy, METRICS["total_assets"]).value
                    li = self.local.annual(ticker, fy, METRICS["total_liabilities"]).value
                    eq = self.local.annual(ticker, fy, METRICS["shareholders_equity"]).value
                except Unavailable:
                    continue
                checked += 1
                self.assertLess(abs(a - li - eq) / a, Decimal("0.015"), f"{ticker} FY{fy}")
        self.assertGreater(checked, 25)

    def test_xbrl_value_matches_independent_table_extraction(self):
        """Deux méthodes indépendantes (iXBRL vs tableau texte du RAG) doivent donner le même NII JPM 2025."""
        try:
            from duomind_research.agents import PlannerAgent, RetrievalAgent
            from duomind_research.table_evidence import find_nii_fact
        except ImportError:
            self.skipTest("module RAG absent")
        db = ROOT / "data" / "duomind_sec_research.sqlite3"
        if not db.is_file():
            self.skipTest("index RAG absent")
        question = "What was JPMorgan net interest income in 2025?"
        evidence = RetrievalAgent().retrieve(db, question, PlannerAgent().plan(question, "JPM", 2025))
        fact = find_nii_fact(evidence, "JPM", 2025, question)
        if fact is None:
            self.skipTest("fait de tableau non trouvé dans l'index")
        xbrl = self.local.annual("JPM", 2025, METRICS["net_interest_income"]).value
        self.assertEqual(Decimal(fact.value_millions_usd) * 10 ** 6, xbrl)

    def test_wfc_2024_balance_matches_consolidated_facts_across_filing_pieces(self):
        self.assertEqual(read_balance(ROOT), (Decimal(1929845000000), Decimal(1748779000000), Decimal(181066000000)))
        self.assertIsNone(read_balance(ROOT / 'tests_analyst'))
        ok, detail = AnalystEngine(ROOT)._balance_sanity('WFC', 2024)
        self.assertTrue(ok)
        self.assertIn('0000072971-25-000066', detail)

    def test_end_to_end_real_question(self):
        out = AnalystEngine(ROOT, ROOT / ".cache" / "duomind_xbrl").answer(
            "Compare JPM et BAC : résultat net, coefficient d'exploitation et ROE en 2025")
        self.assertEqual(out["status"], "ok")
        self.assertTrue(all(c["passed"] for c in out["verification"]["checks"]))


if __name__ == "__main__":
    unittest.main()
