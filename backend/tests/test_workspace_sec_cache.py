from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from companyfacts_cache import read_cache
from main import app


def test_financial_demo_routes_reuse_the_validated_cache(monkeypatch):
    if any(read_cache(cik) is None for cik in (19617, 70858)):
        pytest.skip("JPM and BAC Company Facts snapshots are not available")
    monkeypatch.setenv("SEC_USER_AGENT", "DuoMind tests lab@local.invalid")
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as network, TestClient(app) as client:
        network.side_effect = AssertionError("A cached historical read attempted a network request")
        annual = client.get("/api/finance/compare-banks", params={"bank_a": "JPM", "bank_b": "BAC", "year": 2025})
        quarterly = client.get("/api/finance/quarterly", params={"bank_a": "JPM", "bank_b": "BAC", "year": 2025, "quarter": 2})
        reconciliation = client.get("/api/finance/quality/reconciliation", params={"bank": "BAC", "year": 2024})

    assert annual.status_code == quarterly.status_code == reconciliation.status_code == 200
    assert annual.json()["bank_a"]["ticker"] == "JPM"
    assert quarterly.json()["quarter"] == 2
    assert reconciliation.json()["quality"]["gap_fy_for_q4_vs_latest_usd"] == 159_000_000
    network.assert_not_awaited()


def test_sec_configuration_check_applies_to_known_banks(monkeypatch):
    monkeypatch.setenv("DUOMIND_CORPUS_MODE", "live")
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with TestClient(app) as client:
        assert client.get("/api/sec/company/BAC").status_code == 503
