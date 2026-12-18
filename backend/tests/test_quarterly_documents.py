import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quarterly_documents import cached_records, local_path, load_progress, save_progress, validate_document
from duomind_analyst.quarterly_pilot import APPROVED, extract_pilot


class QuarterlyDocumentTests(unittest.TestCase):
    def test_progress_roundtrip_and_rejects_invalid_journal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "progress.json")
            save_progress({"version": 1, "documents": {"JPM-2025-Q2": {"status": "validated"}}}, path)
            self.assertEqual(load_progress(path)["documents"]["JPM-2025-Q2"]["status"], "validated")
            path.write_text('{"version": 2}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_progress(path)

    def test_validation_rejects_wrong_period_and_identity(self):
        from duomind_analyst.xbrl import load_store
        del load_store
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "filing.html")
            path.write_text("fixture", encoding="utf-8")
            store = SimpleNamespace(meta=SimpleNamespace(sha256="abc", doc_type="10-Q", period_end="2025-06-30", cik="19617"), facts=[1])
            row = {"ticker": "JPM", "end": "2025-06-30"}
            with patch("quarterly_documents.sha256_file", return_value="abc"), patch("duomind_analyst.xbrl.load_store", return_value=store):
                self.assertEqual(validate_document(path, row), "abc")
                store.meta.period_end = "2025-03-31"
                with self.assertRaises(ValueError):
                    validate_document(path, row)
    def test_discovers_only_valid_original_quarterly_filings(self):
        data = {"form": ["10-Q", "10-Q/A", "10-K", "10-Q"],
                "accessionNumber": ["0000019617-25-000123"] * 4,
                "filingDate": ["2025-08-01"] * 4,
                "reportDate": ["2025-06-30"] * 4,
                "primaryDocument": ["jpm.htm", "jpm.htm", "jpm.htm", "../unsafe.htm"]}
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "CIK0000019617-submissions-001.json").write_text(json.dumps(data), encoding="utf-8")
            with patch("quarterly_documents.CACHE_DIR", Path(folder)):
                rows = cached_records("JPM")
        self.assertEqual(list(rows), [(2025, 2)])
        self.assertEqual(rows[(2025, 2)]["accession"], "0000019617-25-000123")
        self.assertEqual(rows[(2025, 2)]["url"], "https://www.sec.gov/Archives/edgar/data/19617/000001961725000123/jpm.htm")
        self.assertEqual(local_path(rows[(2025, 2)]).name, "JPM_2025_Q2_000001961725000123.html")

    def test_rejects_inconsistent_sec_columns(self):
        data = {"form": ["10-Q"], "accessionNumber": [], "filingDate": [], "reportDate": [], "primaryDocument": []}
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "CIK0000019617.json").write_text(json.dumps({"filings": {"recent": data}}), encoding="utf-8")
            with patch("quarterly_documents.CACHE_DIR", Path(folder)):
                self.assertEqual(cached_records("JPM"), {})

    def test_pilot_requires_exact_document_hash_and_period(self):
        accession, digest, concept, context, fact_id = APPROVED[("JPM", "interest_income")]
        fact = SimpleNamespace(unit="iso4217:USD", period=SimpleNamespace(start="2025-04-01"),
                               context_id=context, fact_id=fact_id, value=Decimal(100))
        store = SimpleNamespace(meta=SimpleNamespace(sha256=digest, doc_type="10-Q", period_end="2025-06-30", cik="19617"),
                                conflict=lambda *args: False, find=lambda *args, **kwargs: [fact])
        row = {"accession": accession, "filed": "2025-08-01", "url": "https://www.sec.gov/Archives/example"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "filing.html")
            path.write_text("fixture", encoding="utf-8")
            with patch("duomind_analyst.quarterly_pilot.cached_records", return_value={(2025, 2): row}), \
                 patch("duomind_analyst.quarterly_pilot.local_path", return_value=path), \
                 patch("duomind_analyst.quarterly_pilot._store", return_value=store), \
                 patch("duomind_analyst.quarterly_pilot._context_entities", return_value={context: "19617"}), \
                 patch("duomind_analyst.quarterly_pilot.sha256_file", return_value=digest):
                result = extract_pilot("JPM", "interest_income", 2025, 2)
                self.assertEqual(result["value"], 100)
                self.assertEqual(result["sources"][0]["context_id"], context)
                self.assertIsNone(extract_pilot("JPM", "interest_income", 2025, 3))
                with patch("duomind_analyst.quarterly_pilot.sha256_file", return_value="modified"):
                    self.assertIsNone(extract_pilot("JPM", "interest_income", 2025, 2))
