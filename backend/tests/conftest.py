import pytest


@pytest.fixture(autouse=True)
def isolate_optional_writing_transport(monkeypatch):
    """Unit and API fixtures exercise selection without contacting a paid or local writer."""
    monkeypatch.setenv("DUOMIND_FINANCIAL_WRITING", "off")

