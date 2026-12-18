import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from duomind_analyst.engine import AnalystEngine
from duomind_analyst.planner import plan_question
from duomind_analyst.sources import CompanyFactsSource, RatiosReference, Unavailable
from duomind_analyst.xbrl import load_store, parse_ixbrl
from synthetic import BANK_A, fact, make_backend, make_report


class XbrlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_scale_sign_and_dimensions(self):
        extra = (fact("us-gaap:ProvisionForLoanLeaseAndOtherLosses", "d0", "1,113", sign="-", fid="neg")
                 + fact("us-gaap:Assets", "seg", "7", fid="segassets"))
        path = make_report(self.tmp / "a.html", "JPM", 2025, BANK_A, extra_facts=extra)
        store = parse_ixbrl(path)
        rev = store.find("us-gaap:Revenues", end="2025-12-31", kind="annual")   # dims=() : consolidé seulement
        self.assertEqual([f.value for f in rev], [Decimal(1000) * 10 ** 6])
        prov = store.find("us-gaap:ProvisionForLoanLeaseAndOtherLosses", kind="annual")[0]
        self.assertEqual(prov.value, Decimal(-1113) * 10 ** 6)
        self.assertEqual(store.meta.fiscal_year_focus, "2025")

    def test_rounded_duplicate_keeps_precise_value(self):
        extra = (fact("us-gaap:IncomeTaxesPaidNet", "d0", "5.3", scale=9, decimals="-8", fid="r")
                 + fact("us-gaap:IncomeTaxesPaidNet", "d0", "5,309", scale=6, decimals="-6", fid="p"))
        store = parse_ixbrl(make_report(self.tmp / "b.html", "JPM", 2025, BANK_A, extra_facts=extra))
        fact_ = store.find("us-gaap:IncomeTaxesPaidNet", kind="annual")[0]
        self.assertEqual(fact_.value, Decimal(5309) * 10 ** 6)
        self.assertFalse(store.conflicts)

    def test_true_conflict_is_dropped_not_guessed(self):
        extra = (fact("us-gaap:LitigationSettlementExpense", "d0", "100", fid="x")
                 + fact("us-gaap:LitigationSettlementExpense", "d0", "250", fid="y"))
        store = parse_ixbrl(make_report(self.tmp / "c.html", "JPM", 2025, BANK_A, extra_facts=extra))
        self.assertEqual(store.find("us-gaap:LitigationSettlementExpense"), [])
        self.assertTrue(store.conflict("us-gaap:LitigationSettlementExpense", "2025-12-31"))

    def test_unknown_format_skipped_and_non_ixbrl_rejected(self):
        extra = fact("us-gaap:Foo", "d0", "12", fmt="ixt:something-new")
        store = parse_ixbrl(make_report(self.tmp / "d.html", "JPM", 2025, BANK_A, extra_facts=extra))
        self.assertEqual(store.find("us-gaap:Foo"), [])
        self.assertGreaterEqual(store.skipped, 1)
        plain = self.tmp / "plain.html"
        plain.write_text("<html><body><table><tr><td>Net income 12</td></tr></table></body></html>")
        with self.assertRaises(ValueError):
            parse_ixbrl(plain)

    def test_cache_roundtrip_and_invalidation(self):
        path = make_report(self.tmp / "e.html", "JPM", 2025, BANK_A)
        cache = self.tmp / "cache"
        first = load_store(path, cache)
        second = load_store(path, cache)            # lu depuis le cache
        self.assertEqual(len(first.facts), len(second.facts))
        self.assertEqual(sorted(f.value for f in first.facts), sorted(f.value for f in second.facts))
        make_report(path, "JPM", 2025, {**BANK_A, "us-gaap:Revenues": (1111, 900)})
        self.assertEqual(load_store(path, cache).find("us-gaap:Revenues", kind="annual")[0].value,
                         Decimal(1111) * 10 ** 6)
        self.assertEqual(len(list(cache.glob("e.*.json.gz"))), 1)   # ancien cache supprimé


class PlannerTests(unittest.TestCase):
    def test_entities_metrics_years(self):
        p = plan_question("Compare JPM and Morgan Stanley net income and ROE in 2025")
        self.assertEqual((p.tickers, p.metrics, p.years, p.intent), (["JPM", "MS"], ["net_income", "roe"], [2025], "compare"))

    def test_range_trend_and_group(self):
        p = plan_question("Évolution des revenus de toutes les banques de 2022 à 2024")
        self.assertEqual((len(p.tickers), p.years, p.intent), (6, [2022, 2023, 2024], "compare_trend"))

    def test_clarifications_never_guess(self):
        self.assertIn("Trimestre invalide", plan_question("revenus de Citi au T5 2025").clarification)
        self.assertIn("Aucune banque", plan_question("net income de Tesla 2025").clarification)
        self.assertIn("hors périmètre", plan_question("revenus de JPM en 2031").clarification)
        self.assertIn("Quel trimestre", plan_question("revenus de JPM en 10-Q 2025").clarification)

    def test_quarter_and_interface_defaults(self):
        p = plan_question("revenus au T2 2025", bank="C")
        self.assertEqual((p.tickers, p.quarters, p.periodicity), (["C"], [(2025, 2)], "quarterly"))
        self.assertTrue(plan_question("résultat net", bank="GS", year=2023).assumptions)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.root = make_backend(Path(tempfile.mkdtemp()))
        self.engine = AnalystEngine(self.root)

    def test_compare_derived_and_audit(self):
        out = self.engine.answer("Compare JPM and BAC net income, efficiency ratio and ROE in 2025")
        self.assertEqual(out["status"], "ok", out["verification"])
        json.dumps(out)                                              # entièrement sérialisable
        eff = {c["ticker"]: Decimal(c["value"]) for c in next(r for r in out["results"]
               if r["metric"] == "efficiency_ratio")["cells"]}
        self.assertEqual(eff["JPM"], Decimal(60))                    # 600 / 1000
        self.assertEqual(eff["BAC"], Decimal(50))                    # 400 / 800  (autre concept de revenus)
        roe = {c["ticker"]: Decimal(c["value"]) for c in next(r for r in out["results"] if r["metric"] == "roe")["cells"]}
        self.assertAlmostEqual(float(roe["JPM"]), 200 / ((800 + 700) / 2) * 100, places=6)
        cmp_eff = next(c for c in out["comparisons"] if c["metric"] == "efficiency_ratio")
        self.assertEqual((cmp_eff["leader"], cmp_eff["best"]), ("BAC", "BAC"))   # plus bas = plus favorable
        self.assertTrue(all(c["passed"] for c in out["verification"]["checks"]))
        self.assertTrue(all(e.get("sha256") for e in out["evidence"] if e["method"] == "reported_xbrl"))

    def test_segment_value_never_used_as_consolidated(self):
        out = self.engine.answer("revenus de JPM en 2025")
        cell = out["results"][0]["cells"][0]
        self.assertEqual(Decimal(cell["value"]), Decimal(1000) * 10 ** 6)

    def test_trend_cagr_and_charts(self):
        out = self.engine.answer("Évolution du résultat net de JPM de 2024 à 2025")
        self.assertEqual(out["status"], "ok")
        tr = out["trends"][0]
        self.assertEqual(tr["total_change"]["from"], "FY2024")
        self.assertAlmostEqual(float(tr["total_change"]["value"]), (200 - 150) / 150 * 100, places=6)
        self.assertEqual(out["charts"][0]["type"], "line")

    def test_missing_data_is_reported_not_estimated(self):
        out = self.engine.answer("provision pour pertes de crédit de JPM et BAC en 2025")
        self.assertEqual(out["status"], "no_data")
        self.assertTrue(any("non publié" in i or "NOT_REPORTED" in i or "concept" in i for i in out["issues"]))
        part = self.engine.answer("net income de JPM et WFC en 2025")
        self.assertEqual(part["status"], "partial")
        self.assertTrue(any("WFC" in i for i in part["issues"]))

    def test_restatement_is_flagged(self):
        folder = self.root / ".cache" / "sec_filings_catalogue"
        shifted = {k: (v[1] + (7 if k == "us-gaap:NetIncomeLoss" else 0), None) for k, v in BANK_A.items()}
        make_report(folder / "JPM_2024_000000000000000002.html", "JPM", 2024, {"us-gaap:NetIncomeLoss": (150, None)},
                    with_prior=False)
        make_report(folder / "JPM_2025_000000000000000001.html", "JPM", 2025,
                    {**BANK_A, "us-gaap:NetIncomeLoss": (200, 157)})   # comparatif 2024 retraité (157 ≠ 150)
        out = AnalystEngine(self.root).answer("résultat net de JPM en 2024")
        self.assertTrue(any("retraitée" in w for w in out["results"][0]["cells"][0]["warnings"]))

    def test_audit_catches_a_number_not_in_tables(self):
        out = self.engine.answer("revenus de JPM et BAC en 2025")
        plan = plan_question("revenus de JPM et BAC en 2025")
        checks = self.engine._audit(plan, {}, ["FY2025"], [], [], {}, "JPM a réalisé 987654 de revenus", [])
        self.assertFalse(next(c for c in checks if c["name"] == "nombres du rapport")["passed"])

    def test_not_ixbrl_report_is_reported(self):
        folder = self.root / ".cache" / "sec_filings_catalogue"
        (folder / "WFC_2025_exhibit13.html").write_text("<html><body>plain</body></html>")
        out = self.engine.answer("résultat net de WFC en 2025")
        self.assertEqual(out["status"], "no_data")
        self.assertIn("iXBRL", out["issues"][0])


class CompanyFactsTests(unittest.TestCase):
    @staticmethod
    def _cf():
        def obs(val, start, end, form, accn, filed, fp):
            return {"val": val, "start": start, "end": end, "form": form, "accn": accn, "filed": filed, "fp": fp}
        rev = [obs(100, "2025-01-01", "2025-03-31", "10-Q", "q1", "2025-05-01", "Q1"),
               obs(110, "2025-04-01", "2025-06-30", "10-Q", "q2", "2025-08-01", "Q2"),
               obs(120, "2025-07-01", "2025-09-30", "10-Q", "q3", "2025-11-01", "Q3"),
               obs(110, "2025-01-01", "2025-06-30", "10-Q", "q2", "2025-08-01", "Q2"),   # cumul : à ignorer
               obs(470, "2025-01-01", "2025-12-31", "10-K", "k", "2026-02-20", "FY")]
        assets = [obs(5000, None, "2025-06-30", "10-Q", "q2", "2025-08-01", "Q2")]
        return {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rev}}, "Assets": {"units": {"USD": assets}}}}}

    def setUp(self):
        from duomind_analyst.catalog import METRICS
        self.m, self.src = METRICS, CompanyFactsSource(lambda t: self._cf())

    def test_quarters_direct_and_derived_q4(self):
        self.assertEqual(self.src.quarter("JPM", 2025, 2, self.m["total_revenue"]).value, Decimal(110))
        q4 = self.src.quarter("JPM", 2025, 4, self.m["total_revenue"])
        self.assertEqual((q4.value, q4.method), (Decimal(470 - 330), "derived_q4"))
        self.assertTrue(q4.warnings)

    def test_instant_and_eps_q4_refused(self):
        self.assertEqual(self.src.quarter("JPM", 2025, 2, self.m["total_assets"]).value, Decimal(5000))
        with self.assertRaises(Unavailable) as ctx:
            self.src.quarter("JPM", 2025, 4, self.m["eps_diluted"])
        self.assertEqual(ctx.exception.code, "NOT_ADDITIVE")

    def test_engine_quarterly_and_fallback(self):
        root = make_backend(Path(tempfile.mkdtemp()))
        engine = AnalystEngine(root, companyfacts_loader=lambda t: self._cf())
        out = engine.answer("revenus de JPM au T2 2025")
        self.assertEqual((out["status"], out["results"][0]["cells"][0]["value"]), ("ok", "110"))
        no_src = AnalystEngine(root).answer("revenus de JPM au T2 2025")
        self.assertEqual(no_src["status"], "no_data")
        (root / ".cache" / "sec_filings_catalogue" / "JPM_2025_000000000000000001.html").write_text("<html/>")
        fb = engine.answer("revenus de JPM en 2025")                 # rapport illisible -> companyfacts
        self.assertEqual(Decimal(fb["results"][0]["cells"][0]["value"]), Decimal(470))
        self.assertTrue(any("companyfacts" in w for w in fb["results"][0]["cells"][0]["warnings"]))


class RatiosTests(unittest.TestCase):
    ROWS = [{"bank": "JPM", "year": 2025, "metric": "CET1", "value_pct": 15.7, "status": "CROSS_CHECKED_TWO_FILINGS",
             "source": {"document": "d.html", "accession_number": "a", "sha256": "h", "url": None}},
            {"bank": "BAC", "year": 2025, "metric": "CET1", "value_pct": 11.9, "status": "REVIEW_REQUIRED", "source": {}},
            {"bank": "GS", "year": 2025, "metric": "NIM", "value_pct": None, "status": "DEFINITION_A_VERIFIER",
             "quality_note": "NIM non comparable", "source": {}}]

    def test_validated_used_unvalidated_and_missing_refused(self):
        root = make_backend(Path(tempfile.mkdtemp()))
        engine = AnalystEngine(root)
        engine.ratios = RatiosReference(root, loader=lambda: self.ROWS)
        out = engine.answer("CET1 de JPM et BAC en 2025")
        codes = {c["ticker"]: c.get("code") or c["status"] for c in out["results"][0]["cells"]}
        self.assertEqual(codes, {"JPM": "ok", "BAC": "NOT_VALIDATED"})
        gs = engine.answer("NIM de GS en 2025")
        self.assertIn("non comparable", gs["issues"][0])


if __name__ == "__main__":
    unittest.main()
