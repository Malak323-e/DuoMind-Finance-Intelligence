"""Régressions reproduites pendant la revue de l'archive Claude (sans réseau ni documents réels)."""
import tempfile
import unittest
from pathlib import Path
from duomind_analyst.catalog import METRICS
from duomind_analyst.planner import plan_question
from duomind_analyst.sources import RatiosReference, Unavailable
from duomind_analyst.engine import AnalystEngine
from synthetic import make_backend

class PlannerRegressionTests(unittest.TestCase):
    def test_lowercase_tickers(self):
        self.assertEqual(plan_question("jpm vs bac").tickers, ["JPM", "BAC"])
    def test_french_between_dates(self):
        self.assertEqual(plan_question("entre 2021 et 2025, compare JPM et BAC").years, [2021, 2022, 2023, 2024, 2025])
    def test_global_best_without_ticker(self):
        self.assertEqual(len(plan_question("qui a le meilleur CET1 ?", bank="JPM").tickers), 6)
    def test_ambiguous_morgan_even_with_default(self):
        self.assertIn("ambigu", plan_question("Morgan", bank="JPM").clarification)

class RatioRegressionTests(unittest.TestCase):
    def test_human_reviewed_allowed(self):
        root = Path(tempfile.mkdtemp())
        src = RatiosReference(root, loader=lambda: [{"bank":"JPM", "year":2025, "metric":"CET1", "value_pct":15.4, "status":"SOURCE_REVUE_MANUELLEMENT", "integrity_snapshot_ok":True}])
        self.assertEqual(str(src.annual("JPM",2025,METRICS["cet1"]).value),"15.4")
    def test_pending_rejected(self):
        root = Path(tempfile.mkdtemp())
        src = RatiosReference(root, loader=lambda: [{"bank":"JPM", "year":2025, "metric":"CET1", "value_pct":15.4, "status":"AUTO_CONTEXT_CHECKED_REVIEW_PENDING"}])
        with self.assertRaises(Unavailable) as exc:
            src.annual("JPM",2025,METRICS["cet1"])
        self.assertEqual(exc.exception.code,"NOT_VALIDATED")
    def test_failed_integrity_rejected(self):
        src=RatiosReference(Path(tempfile.mkdtemp()), loader=lambda: [{"bank":"JPM", "year":2025, "metric":"CET1", "value_pct":15.4, "status":"CROSS_CHECKED_TWO_FILINGS", "integrity_snapshot_ok":False}])
        with self.assertRaises(Unavailable) as exc:
            src.annual("JPM",2025,METRICS["cet1"])
        self.assertEqual(exc.exception.code,"BLOCKED_SOURCE_INTEGRITY")
    def test_loader_error_no_unsafe_csv_fallback(self):
        def broken():
            raise ValueError("tampered evidence")
        src=RatiosReference(Path(tempfile.mkdtemp()),loader=broken)
        with self.assertRaises(Unavailable) as exc:
            src.annual("JPM",2025,METRICS["cet1"])
        self.assertEqual(exc.exception.code,"RATIO_SOURCE_ERROR")

class AuditRegressionTests(unittest.TestCase):
    def test_cet1_name_is_not_a_financial_number(self):
        tokens = AnalystEngine._number_tokens('Ratio CET1 : 15,7 % ; autre nombre 99')
        self.assertNotIn('1', tokens)
        self.assertIn('15.7', tokens)
        self.assertIn('99', tokens)

    def test_missing_balance_not_marked_passed(self):
        root=make_backend(Path(tempfile.mkdtemp()))
        eng=AnalystEngine(root)
        # No WFC report available in synthetic backend.
        out=eng.answer("net income de JPM et WFC en 2025")
        ch=next(c for c in out["verification"]["checks"] if c["name"]=="cohérence du bilan")
        self.assertIsNone(ch["passed"])
        self.assertIn("Non testé", ch["detail"])

if __name__ == "__main__": unittest.main()
