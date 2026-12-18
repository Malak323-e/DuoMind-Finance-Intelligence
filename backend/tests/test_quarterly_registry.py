from unittest.mock import patch

from build_quarterly_registry import build


def test_registry_never_approves_candidate_by_name_and_rejects_amount_as_ratio():
    candidates = {"concepts": [
        {"bank": "GS", "metric_candidate": "cet1", "concept": "us-gaap:CommonEquityTierOneCapital", "unit": "iso4217:USD", "classification": "candidate_non_validated"},
        {"bank": "BAC", "metric_candidate": "net_loans", "concept": "bac:SomeLoans", "unit": "iso4217:USD", "classification": "candidate_non_validated"},
    ]}
    with patch("build_quarterly_registry.cached_records", return_value={}):
        entries = build(candidates, approved={})["entries"]
    assert entries[0]["status"] == "rejected_for_ratio"
    assert entries[1]["status"] == "candidate_unreviewed"
