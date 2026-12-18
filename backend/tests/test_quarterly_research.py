from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from main import app

from duomind_research.quarterly_index import index_document, search


def test_quarter_index_is_separate_and_filters_bank_year_and_quarter(tmp_path):
    document = tmp_path / "filing.html"
    document.write_text("fixture", encoding="utf-8")
    entry = {"ticker": "JPM", "year": 2025, "quarter": 2, "accession": "synthetic", "url": "https://www.sec.gov/Archives/example",
             "sha256": "abc", "status": "validated"}
    db = tmp_path / "test.sqlite3"
    with patch("duomind_research.quarterly_index.local_path", return_value=document), \
         patch("duomind_research.quarterly_index.sha256_file", return_value="abc"), \
         patch("duomind_research.quarterly_index.visible_text", return_value="Credit risk exposure and credit risk management in the current quarter."):
        assert index_document(db, entry)["status"] == "indexed"
        assert index_document(db, entry)["status"] == "cached"
        evidence = search(db, "JPM", 2025, 2, "credit risk", "credit")
        assert len(evidence) == 1
        assert evidence[0]["doc_type"] == "10-Q"
        assert evidence[0]["quarter"] == 2
        assert search(db, "JPM", 2025, 1, "credit risk", "credit") == []
        assert search(db, "BAC", 2025, 2, "credit risk", "credit") == []
        with pytest.raises(ValueError):
            search(db, "JPM", 2025, 2, "credit risk", "invented")
        with patch("duomind_research.quarterly_index.sha256_file", return_value="changed"):
            with pytest.raises(ValueError):
                index_document(db, entry)


def test_quarter_route_requires_explicit_period_and_rejects_unverified_section(tmp_path):
    with patch("duomind_research.router.DB", tmp_path / "research.sqlite3"), TestClient(app) as client:
        payload = {"question": "credit risk", "bank": "BAC", "year": 2025, "quarter": 2}
        response = client.post("/api/research/quarterly/search", json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "no_results"
        payload["section"] = "risk factors"
        assert client.post("/api/research/quarterly/search", json=payload).status_code == 422
        payload.pop("section")
        payload["quarter"] = 4
        assert client.post("/api/research/quarterly/search", json=payload).status_code == 422
