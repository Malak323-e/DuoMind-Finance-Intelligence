from decimal import Decimal

import pytest

from duomind_insights.analysis import FinancialFact
from duomind_insights.authoring import validate_sentence
from duomind_insights.models import Record, Source
from duomind_research.risk_topics import risk_facets


def test_natural_comparison_preserves_roles_units_and_scope():
    def record(bank, amount):
        return Record("roa", bank, "FY2025", Decimal(amount), "pct", "verified",
                      sources=(Source(bank, "filing", "https://www.sec.gov/Archives/"),))
    fact = FinancialFact("F1", "gap", record("BAC", "0.91"), record("JPM", "1.35"), Decimal(".44"), "pp", False).render(False)
    assert validate_sentence("En @P, @B dépasse @L de @V sur @M.", fact, False) == "En 2025, JPM dépasse BAC de 0,44 point de pourcentage sur le ROA."
    for text in ["En @P, @L dépasse @B de @V sur @M.", "En @P, @B dépasse @L de 5 % sur @M.",
                 "En @P, @B dépasse @L de @V sur @M grâce au crédit.", "En 2023, @B dépasse @L de @V sur @M."]:
        assert validate_sentence(text, fact, False) is None


def test_loss_word_alone_does_not_establish_consequences():
    assert "consequence" not in risk_facets("We measure the probability of default and historical losses.")
    assert "consequence" in risk_facets("Market volatility could lead to financial losses.")

