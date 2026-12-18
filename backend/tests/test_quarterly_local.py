from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from duomind_analyst.quarterly_local import exact_quarter


def test_local_quarter_requires_verified_source_and_exact_period(tmp_path):
    path = tmp_path / "10q.html"
    path.write_text("fixture", encoding="utf-8")
    entry = {"status": "validated", "end": "2025-06-30", "sha256": "abc", "accession": "synthetic",
             "filed": "2025-08-01", "url": "https://www.sec.gov/Archives/example"}
    fact = SimpleNamespace(unit="iso4217:USD", period=SimpleNamespace(start="2025-04-01"),
                           value=Decimal("42"), context_id="ctx", fact_id="id")
    store = SimpleNamespace(meta=SimpleNamespace(sha256="abc", doc_type="10-Q", period_end="2025-06-30", cik="19617"),
                            conflict=lambda *args: False, find=lambda *args, **kwargs: [fact])
    with patch("duomind_analyst.quarterly_local.load_progress", return_value={"documents": {"JPM-2025-Q2": entry}}), \
         patch("duomind_analyst.quarterly_local.local_path", return_value=path), \
         patch("duomind_analyst.quarterly_local.sha256_file", return_value="abc"), \
         patch("duomind_analyst.quarterly_local._store", return_value=store), \
         patch("duomind_analyst.quarterly_local._context_entities", return_value={"ctx": "19617"}):
        result = exact_quarter("JPM", 2025, 2, "us-gaap:NetIncomeLoss", "flow")
        assert result["value"] == 42
        assert result["sources"][0]["context_id"] == "ctx"
        assert exact_quarter("JPM", 2025, 2, "custom:NetIncomeLoss", "flow") is None
        with patch("duomind_analyst.quarterly_local._context_entities", return_value={"ctx": "70858"}):
            assert exact_quarter("JPM", 2025, 2, "us-gaap:NetIncomeLoss", "flow") is None
        fact.period.start = "2025-01-01"
        assert exact_quarter("JPM", 2025, 2, "us-gaap:NetIncomeLoss", "flow") is None
        with patch("duomind_analyst.quarterly_local.sha256_file", return_value="modified"):
            assert exact_quarter("JPM", 2025, 2, "us-gaap:NetIncomeLoss", "flow") is None


def test_analyst_can_use_same_exact_reader_for_local_10q():
    from duomind_analyst.engine import AnalystEngine
    from duomind_analyst.catalog import METRICS
    from quarterly_documents import ROOT
    data = {"value": 100, "period_start": "2025-04-01", "period_end": "2025-06-30",
            "warning": "Review", "sources": [{"form": "10-Q", "sha256": "x", "concept": "us-gaap:NetIncomeLoss"}]}
    with patch("duomind_analyst.quarterly_local.exact_quarter", return_value=data):
        result = AnalystEngine(Path(ROOT))._base("JPM", ("Q", 2025, 2), METRICS["net_income"])
    assert result.value == Decimal(100)
    assert result.method == "reported_xbrl"
    assert result.source["form"] == "10-Q"


def test_analyst_warns_when_companyfacts_versions_disagree():
    from duomind_analyst.catalog import METRICS
    from duomind_analyst.sources import CompanyFactsSource
    concept = "us-gaap:NetIncomeLoss"
    first = {"val": 10, "form": "10-Q", "start": "2025-04-01", "end": "2025-06-30", "filed": "2025-08-01", "accn": "old"}
    revised = {**first, "val": 11, "filed": "2026-08-01", "accn": "new"}
    facts = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [first, revised]}}}}}
    result = CompanyFactsSource(lambda _: facts).quarter("JPM", 2025, 2, METRICS["net_income"])
    assert result.value == Decimal(11)
    assert result.source["concept"] == concept
    assert any("versions SEC" in warning for warning in result.warnings)
