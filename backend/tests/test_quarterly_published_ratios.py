from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from duomind_analyst.quarterly_published_ratios import published_ratios
from main import app
from quarterly_documents import cached_records, local_path


def test_other_banks_and_periods_do_not_invent_ratios():
    assert published_ratios("BAC", 2025, 2) == []
    assert published_ratios("JPM", 2024, 2) == []
    with TestClient(app) as client:
        assert client.get("/api/finance/quarterly/published-ratios", params={"bank": "JPM", "year": 2025, "quarter": 5}).status_code == 400


def test_changed_document_is_not_accepted():
    with patch("duomind_analyst.quarterly_published_ratios.cached_records", return_value={(2025, 2): {"accession": "0000019617-25-000615"}}), \
         patch("duomind_analyst.quarterly_published_ratios.local_path", return_value=Path("unused")), \
         patch("duomind_analyst.quarterly_published_ratios.validate_document", return_value="wrong hash"):
        assert published_ratios("JPM", 2025, 2) == []


def test_local_published_ratio_has_source_and_blocks_comparison():
    record = cached_records("JPM").get((2025, 2))
    if not record or not local_path(record).is_file():
        pytest.skip("Document SEC pilote absent localement")
    result = published_ratios("JPM", 2025, 2)
    assert len(result) == 1
    assert result[0]["value"] == "1.35"
    assert result[0]["method"] == "published"
    assert result[0]["comparison_allowed"] is False
    assert result[0]["source"]["accession_number"] == "0000019617-25-000615"
