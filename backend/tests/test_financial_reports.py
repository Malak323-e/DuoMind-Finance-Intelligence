import csv
import io
import json
import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from duomind_insights.models import Collection, Comparison, Record, Source
from duomind_insights.orchestrator import InsightsOrchestrator, ProviderUnavailable
from main import app

SCOPED = {"view": "analyst", "banks": ["JPM", "BAC"], "periods": ["Q1 2025", "Q2 2025"],
          "metrics": ["net_income"], "language": "fr"}
SEC = "https://www.sec.gov/Archives/edgar/data/19617/000001961725000615/"


def collect(_):
    rows = [
        Record("net_income", "JPM", "Q1 2025", Decimal("1000000000"), "USD", "published",
               sources=(Source("JPM", "0000019617-25-000615", SEC),), warnings=(" =UNTRUSTED",)),
        Record("net_income", "JPM", "Q2 2025", Decimal("2000000000"), "USD", "published",
               sources=(Source("JPM", "0000019617-25-000615", SEC),)),
        Record("net_income", "BAC", "Q1 2025", Decimal("-3000000"), "USD", "published"),
        Record("net_income", "BAC", "Q2 2025", None, "USD", "missing"),
    ]
    return Collection(rows, [Comparison("qoq", rows[0], rows[1], Decimal("1000000000"), "USD")])


def pdf_text(content):
    reader = PdfReader(io.BytesIO(content))
    return reader, " ".join(" ".join(page.extract_text().split()) for page in reader.pages)


class FinancialReportsTest(unittest.TestCase):
    def setUp(self):
        self.orchestrator = InsightsOrchestrator()
        self.orchestrator.collection.collect = AsyncMock(side_effect=collect)
        self.orchestrator.provider.generate = AsyncMock(return_value=json.dumps({
            "observations": [{"fact_id": "F1", "emphasis": "highlight", "reading": "profitability"}],
            "paragraphs": [{"topic": "overview", "prose": "Pour la rentabilité : [F1]"},
                           {"topic": "chart", "prose": "[F1]"}],
            "follow_up": None,
        }))
        patches = [
            patch("duomind_insights.router.orchestrator", self.orchestrator),
            patch.dict("os.environ", {"GROQ_API_KEY": "Test-key", "GROQ_MODEL": "test-model"}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = self.enterContext(TestClient(app))

    def export(self, output, scope=None):
        return self.client.post(f"/api/insights/exports/{output}", json=scope or SCOPED,
                                headers={"Origin": "http://127.0.0.1:3000"})

    def test_csv_and_xlsx_preserve_filters_units_sources_missing_and_text_safety(self):
        csv_response = self.export("csv")
        self.assertEqual(csv_response.status_code, 200)
        self.assertTrue(csv_response.content.startswith(b"\xef\xbb\xbf"))
        csv_rows = list(csv.DictReader(io.StringIO(csv_response.content.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(len(csv_rows), 4)
        self.assertEqual(csv_rows[0]["Avertissements"], "' =UNTRUSTED")
        self.assertEqual((csv_rows[2]["Valeur"], csv_rows[3]["Valeur"]), ("-3000000", ""))
        self.assertEqual(set(row["Période"] for row in csv_rows), {"Q1 2025", "Q2 2025"})
        response = self.export("xlsx")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-duomind-report-status"], "data_only")
        self.assertIn("Content-Disposition", response.headers["access-control-expose-headers"])
        self.assertIn("JPM-BAC-Q12025-Q22025.xlsx", response.headers["content-disposition"])
        self.assertTrue(response.headers["x-duomind-trace-id"])
        book = load_workbook(io.BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["Synthèse", "Données financières", "Historique trimestriel",
                                           "Sources SEC", "Qualité et traçabilité"])
        sheet = book["Données financières"]
        self.assertEqual((sheet["E4"].value, sheet["E5"].value), (-3000000, None))
        self.assertEqual((sheet["K2"].data_type, sheet["K2"].value), ("s", "' =UNTRUSTED"))
        self.assertEqual(sheet["F2"].value, "USD")
        self.assertEqual(book["Sources SEC"]["E2"].value, SEC)
        self.orchestrator.provider.generate.assert_not_awaited()

    def test_report_pdf_and_ai_pdf_reuse_the_validated_dashboard_result(self):
        first = self.client.post("/api/insights/financial", json=SCOPED)
        self.assertEqual(first.json()["origin"], "groq")
        full = self.export("full-pdf")
        analysis = self.export("ai-pdf")
        self.assertEqual((full.status_code, analysis.status_code), (200, 200))
        self.assertEqual(full.headers["x-duomind-report-status"], "validated")
        reader, full_text = pdf_text(full.content)
        self.assertGreaterEqual(len(reader.pages), 2)
        self.assertIn("Rapport financier comparatif", full_text)
        self.assertIn("Résumé exécutif", full_text)
        self.assertIn("Sélection des faits par Groq · Texte financier rédigé par Python · Cache", full_text)
        self.assertIn("T2 2025", full_text)
        self.assertIn("Méthodologie et traçabilité", full_text)
        self.assertIn("ReportGenerationAgent / generated", full_text)
        self.assertTrue(any(page.get("/Annots") for page in reader.pages))
        self.assertTrue(any(b" re" in page.get_contents().get_data() for page in reader.pages[1:]))
        _, ai_text = pdf_text(analysis.content)
        self.assertIn("Sélection des faits par Groq · Texte financier rédigé par Python · Cache", ai_text)
        self.assertIn("Pour la rentabilité", ai_text)
        self.assertIn("Entre le premier trimestre 2025 et le deuxième trimestre 2025", ai_text)
        self.assertNotIn("Données financières", ai_text)
        for text in (full_text, ai_text):
            self.assertIn("Conclusion financière Lecture déterministe du rapport", text)
            self.assertEqual(text.count("Pour la rentabilité"), 1)
        self.orchestrator.provider.generate.assert_awaited_once()

    def test_groq_rate_limit_labels_the_fallback_in_both_reports(self):
        self.orchestrator.provider.generate.side_effect = ProviderUnavailable("groq_rate_limit")
        full = self.export("full-pdf")
        self.assertEqual(full.headers["x-duomind-report-status"], "unavailable")
        _, full_text = pdf_text(full.content)
        self.assertIn("quota Groq", full_text)
        self.assertIn("Commentaire déterministe", full_text)
        _, ai_text = pdf_text(self.export("ai-pdf").content)
        self.assertIn("Analyse Groq indisponible", ai_text)
        self.assertIn("Commentaire déterministe", ai_text)
        self.assertNotIn("Analyse Groq validée", ai_text)
        self.orchestrator.provider.generate.assert_awaited_once()

    def test_global_pdf_reuses_the_matching_executive_summary_instead_of_requesting_per_chart(self):
        def wider_collection(scope):
            data = collect(scope)
            data.records.append(Record("total_liabilities", "JPM", "Q2 2025", Decimal("700"), "USD", "published",
                                       sources=(Source("JPM", "0000019617-25-000615", SEC),)))
            return data

        self.orchestrator.collection.collect.side_effect = wider_collection
        global_scope = {**SCOPED, "view": "executive", "quarterly": True}
        global_scope.pop("metrics")
        result = self.client.post("/api/insights/financial", json=global_scope).json()
        exported = self.export("global-pdf")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("rapport-global", exported.headers["content-disposition"])
        _, text = pdf_text(exported.content)
        self.assertIn("Ensemble des indicateurs disponibles", text)
        self.assertEqual(exported.headers["x-duomind-report-status"], "partially_validated")
        self.assertIn("Les faits financiers cités couvrent 1 des 2 indicateurs documentés.", text)
        self.assertIn(result["narrative"][0]["text"], text)
        self.orchestrator.provider.generate.assert_awaited_once()

    def test_bad_filters_and_failed_collection_have_actionable_status(self):
        invalid = self.export("csv", {**SCOPED, "periods": ["FY2025", "Q2 2025"]})
        self.assertEqual(invalid.status_code, 422)
        self.orchestrator.collection.collect.side_effect = ValueError("test")
        unavailable = self.export("csv")
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.json()["detail"]["code"], "report_data_unavailable")
