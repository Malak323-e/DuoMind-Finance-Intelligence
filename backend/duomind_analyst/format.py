"""Formats français déterministes pour les montants, ratios et variations."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

NNBSP = "\u202f"


def fr_number(x: Decimal, decimals: int) -> str:
    q = x.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f"{q:,.{decimals}f}".replace(",", NNBSP).replace(".", ",")


def fmt_value(unit: str, value: Decimal, exact: bool = False, ratio_ref: bool = False) -> str:
    if unit == "pct":
        return f"{fr_number(value, 2)} %"
    if unit == "USD/share":
        return f"{fr_number(value, 2)} $"
    a = abs(value)
    if exact:
        m = value / Decimal(10) ** 6
        return f"{fr_number(m, 0 if m == m.to_integral_value() else 1)} M$"
    if a >= Decimal(10) ** 9:
        return f"{fr_number(value / Decimal(10) ** 9, 2)} Md$"
    if a >= Decimal(10) ** 6:
        return f"{fr_number(value / Decimal(10) ** 6, 1)} M$"
    return f"{fr_number(value, 0)} $"


def fmt_pct_change(x: Decimal) -> str:
    return f"{'+' if x > 0 else ''}{fr_number(x, 2)} %"


def fmt_points(x: Decimal) -> str:
    return f"{'+' if x > 0 else ''}{fr_number(x, 2)} pt"


def fmt_points_abs(x: Decimal) -> str:
    return f"{fr_number(abs(x), 2)} pt"


def chart_number(unit: str, value: Decimal) -> float:
    """Valeur numérique pour les graphiques : Md$ pour les montants."""
    if unit == "USD":
        return float((value / Decimal(10) ** 9).quantize(Decimal("0.001")))
    return float(value.quantize(Decimal("0.01")))
