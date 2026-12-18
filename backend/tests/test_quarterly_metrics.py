import unittest
from unittest.mock import AsyncMock, patch

from quarterly import CONCEPTS, INSTANT_METRICS, QUARTERLY_METRICS, _quarter_change, extract_quarter
from fastapi.testclient import TestClient
from main import app


def fact(value, end, form, period, start=None):
    item = {"val": value, "end": end, "form": form, "fp": period,
            "fy": 2025, "filed": "2026-02-01", "accn": "synthetic-accession"}
    if start:
        item["start"] = start
    return item


def facts(tag, observations):
    return {"facts": {"us-gaap": {tag: {"units": {"USD": observations}}}}}


class QuarterlyMetricsTests(unittest.TestCase):
    def test_all_metrics_have_explicit_kind_and_concept(self):
        self.assertEqual(set(CONCEPTS), set(QUARTERLY_METRICS))
        self.assertIn("deposits", INSTANT_METRICS)
        self.assertNotIn("net_interest_income", INSTANT_METRICS)

    def test_deposits_are_instant_not_quarter_flow(self):
        cf = facts("Deposits", [fact(200, "2025-06-30", "10-Q", "Q2")])
        value = extract_quarter(cf, "deposits", 2025, 2)
        self.assertEqual(value["value"], 200)
        self.assertIsNone(value["period_start"])
        self.assertEqual(value["method"], "reported_instant")
        self.assertEqual(value["quality_status"], "reported")

    def test_nii_q2_ytd_difference_and_q4_have_review_warning(self):
        cf = facts("InterestIncomeExpenseNet", [
            fact(10, "2025-03-31", "10-Q", "Q1", "2025-01-01"),
            fact(24, "2025-06-30", "10-Q", "Q2", "2025-01-01"),
            fact(40, "2025-09-30", "10-Q", "Q3", "2025-01-01"),
            fact(60, "2025-12-31", "10-K", "FY", "2025-01-01"),
        ])
        q2 = extract_quarter(cf, "net_interest_income", 2025, 2)
        q4 = extract_quarter(cf, "net_interest_income", 2025, 4)
        self.assertEqual((q2["value"], q2["method"]), (14, "derived_ytd_difference"))
        self.assertEqual((q4["value"], q4["method"]), (20, "derived_annual_minus_9m"))
        self.assertEqual(q4["quality_status"], "review_required")
        self.assertEqual(len(q4["sources"]), 2)
        self.assertIn("versions comptables", q4["warning"])

    def test_missing_provision_is_not_invented(self):
        self.assertIsNone(extract_quarter(facts("ProvisionForLoanLeaseAndOtherLosses", []), "provision", 2025, 1))

    def test_interest_flows_use_explicit_operating_concepts(self):
        self.assertEqual(CONCEPTS["interest_income"], "InterestAndDividendIncomeOperating")
        self.assertEqual(CONCEPTS["interest_expense"], "InterestExpenseOperating")
        cf = facts("InterestExpenseOperating", [fact(42, "2025-03-31", "10-Q", "Q1", "2025-01-01")])
        self.assertEqual(extract_quarter(cf, "interest_expense", 2025, 1)["value"], 42)
        self.assertIsNone(extract_quarter(cf, "interest_income", 2025, 1))

    def test_single_bank_availability_preserves_missing_and_provenance(self):
        cf = facts("Deposits", [fact(200, "2025-06-30", "10-Q", "Q2")])
        with patch.dict("os.environ", {"SEC_USER_AGENT": "test researcher test@university.edu"}), \
             patch("quarterly.get_company", new=AsyncMock(return_value={"cik": "1"})), \
             patch("quarterly.load_company_facts", new=AsyncMock(return_value=cf)), \
             patch("duomind_analyst.quarterly_local.exact_quarter", return_value=None), \
             patch("duomind_analyst.quarterly_pilot.extract_pilot", return_value=None), TestClient(app) as client:
            result = client.get("/api/finance/quarterly/availability", params={"bank": "WFC", "year": 2025}).json()
        deposits = next(row for row in result["metrics"] if row["metric"] == "deposits")
        self.assertEqual(deposits["quarters"][0]["status"], "unavailable")
        self.assertEqual(deposits["quarters"][1]["fact"]["sources"][0]["accession_number"], "synthetic-accession")
        self.assertEqual(deposits["quarters"][3]["status"], "unavailable")

    def test_comparison_keeps_single_bank_value_without_difference(self):
        cf = facts("Deposits", [fact(200, "2025-06-30", "10-Q", "Q2")])
        with patch.dict("os.environ", {"SEC_USER_AGENT": "test researcher test@university.edu"}), \
             patch("quarterly.get_company", new=AsyncMock(side_effect=[{"cik": "1", "name": "A"}, {"cik": "2", "name": "B"}])), \
             patch("quarterly.load_company_facts", new=AsyncMock(side_effect=[cf, {}])), \
             patch("duomind_analyst.quarterly_local.exact_quarter", return_value=None), \
             patch("duomind_analyst.quarterly_pilot.extract_pilot", return_value=None), TestClient(app) as client:
            response = client.get("/api/finance/quarterly", params={"bank_a": "JPM", "bank_b": "BAC", "year": 2025, "quarter": 2})
        self.assertEqual(response.status_code, 200)
        row = next(r for r in response.json()["comparison"] if r["metric"] == "deposits")
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["bank_a"]["value"], 200)
        self.assertEqual(row["bank_a"]["sources"][0]["accession_number"], "synthetic-accession")
        self.assertIsNone(row["bank_b"])
        self.assertIsNone(row["difference_billions"])

    def test_change_rejects_ytd_wrong_unit_and_wrong_quarter(self):
        source = [{"form": "10-Q"}]
        q1 = {"value": 10, "unit": "USD", "period_start": "2025-01-01", "period_end": "2025-03-31", "sources": source, "method": "reported_3_months"}
        q2_ytd = {"value": 24, "unit": "USD", "period_start": "2025-01-01", "period_end": "2025-06-30", "sources": source, "method": "reported_3_months"}
        self.assertEqual(_quarter_change(q2_ytd, q1, metric="net_income", comparison="qoq")["status"], "unavailable")
        q2 = {**q2_ytd, "period_start": "2025-04-01"}
        self.assertEqual(_quarter_change(q2, q1, metric="net_income", comparison="qoq")["status"], "review_required")
        self.assertEqual(_quarter_change({**q2, "unit": "EUR"}, q1, metric="net_income", comparison="qoq")["status"], "unavailable")
        self.assertEqual(_quarter_change(q2, q1, metric="net_income", comparison="yoy")["status"], "unavailable")

    def test_q4_balance_is_reported_instant_not_annual_minus_ytd(self):
        cf = facts("Deposits", [fact(900, "2025-12-31", "10-K", "FY"), fact(100, "2025-09-30", "10-Q", "Q3")])
        value = extract_quarter(cf, "deposits", 2025, 4)
        self.assertEqual((value["value"], value["method"]), (900, "reported_instant"))

    def test_change_rejects_different_concepts(self):
        source = [{"form": "10-Q"}]
        q1 = {"value": 10, "unit": "USD", "period_start": "2025-01-01", "period_end": "2025-03-31", "sources": source, "method": "reported_3_months", "concept": "us-gaap:A"}
        q2 = {**q1, "period_start": "2025-04-01", "period_end": "2025-06-30", "concept": "us-gaap:B"}
        self.assertEqual(_quarter_change(q2, q1, metric="net_income", comparison="qoq")["status"], "unavailable")

    def test_two_values_with_different_concepts_keep_values_but_block_difference(self):
        from quarterly import compare_quarterly
        from unittest.mock import patch as mock_patch
        import asyncio
        base = {"value": 100, "billions": 0.0, "unit": "USD", "period_start": "2025-04-01",
                "period_end": "2025-06-30", "method": "reported_3_months", "sources": []}
        with patch.dict("os.environ", {"SEC_USER_AGENT": "test researcher test@university.edu"}), \
             patch("quarterly.get_company", new=AsyncMock(return_value={"cik": "1", "name": "Bank"})), \
             patch("quarterly.load_company_facts", new=AsyncMock(return_value={})), \
             mock_patch("quarterly.QUARTERLY_METRICS", {"net_income": "Net income"}), \
             mock_patch("quarterly.extract_quarter", side_effect=[{**base, "concept": "us-gaap:A"}, {**base, "concept": "us-gaap:B"}]):
            row = asyncio.run(compare_quarterly("JPM", "BAC", 2025, 2))["comparison"][0]
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["bank_a"]["value"], 100)
        self.assertEqual(row["bank_b"]["value"], 100)
        self.assertIsNone(row["difference_billions"])

    def test_changes_do_not_invent_missing_or_mislead_on_negative_base(self):
        self.assertEqual(_quarter_change(None, {"value": 1})["status"], "unavailable")
        self.assertIsNone(_quarter_change({"value": 5}, {"value": -2})["percent"])
        positive = _quarter_change({"value": 120}, {"value": 100})
        self.assertEqual(positive["percent"], 20)
        self.assertEqual(positive["status"], "review_required")

    def test_history_rejects_bad_metric_and_period_before_fetching(self):
        with TestClient(app) as client:
            params = {"bank_a": "JPM", "bank_b": "BAC", "metric": "nim"}
            self.assertEqual(client.get("/api/finance/quarterly/history", params=params).status_code, 400)
            params["metric"] = "net_income"
            params["start_year"] = 2019
            self.assertEqual(client.get("/api/finance/quarterly/history", params=params).status_code, 400)

    def test_history_uses_prior_quarter_and_prior_year_with_sources(self):
        observations = []
        for year, base in ((2024, 100), (2025, 200)):
            for quarter, suffix in enumerate(("03-31", "06-30", "09-30", "12-31"), 1):
                item = fact((base + quarter) * 1_000_000_000, f"{year}-{suffix}", "10-K" if quarter == 4 else "10-Q", "FY" if quarter == 4 else f"Q{quarter}")
                item["fy"] = year
                observations.append(item)
        cf = facts("Deposits", observations)
        with patch.dict("os.environ", {"SEC_USER_AGENT": "test researcher test@university.edu"}), \
             patch("quarterly.get_company", new=AsyncMock(return_value={"cik": "1"})), \
             patch("quarterly.load_company_facts", new=AsyncMock(return_value=cf)), TestClient(app) as client:
            response = client.get("/api/finance/quarterly/history", params={
                "bank_a": "JPM", "bank_b": "BAC", "metric": "deposits", "start_year": 2024, "end_year": 2025,
            })
        self.assertEqual(response.status_code, 200)
        result = response.json()
        q1_2025 = result["points"][4]
        self.assertEqual(q1_2025["bank_a"]["value"], 201_000_000_000)
        self.assertEqual(q1_2025["bank_a_qoq"]["status"], "review_required")
        self.assertEqual(q1_2025["bank_a_qoq"]["difference_billions"], 97)
        self.assertEqual(q1_2025["bank_a_yoy"]["percent"], round((201 - 101) / 101 * 100, 2))
        self.assertEqual(q1_2025["bank_a"]["period_end"], "2025-03-31")
        self.assertEqual(q1_2025["bank_a"]["sources"][0]["accession_number"], "synthetic-accession")


if __name__ == "__main__":
    unittest.main()
