from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from duomind_analyst.catalog import ENTITIES

from .analysis import CATALOG_EN, CATALOG_FR
from .models import InsightsRequest, InsightsResult, PreparedData, Record, Source

Output = Literal["full-pdf", "global-pdf", "ai-pdf", "xlsx", "csv"]
RATIO_UNITS = {"pct", "%"}
MIME = {
    "full-pdf": "application/pdf", "global-pdf": "application/pdf", "ai-pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def period_key(period: str) -> tuple[int, int]:
    return int(period[-4:]), int(period[1]) if period.startswith("Q") else 0


def period_label(period: str, english: bool) -> str:
    year, quarter = period_key(period)
    if quarter:
        return f"{'Q' if english else 'T'}{quarter} {year}"
    return f"{'FY' if english else 'Exercice'} {year}"


def metric_label(metric: str, english: bool) -> str:
    return (CATALOG_EN if english else CATALOG_FR).get(metric, metric)


def display_unit(unit: str) -> str:
    return "%" if unit in RATIO_UNITS else unit


def number(value: Decimal, english: bool, places: int | None = None) -> str:
    if places is not None:
        value = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    shown = f"{value:,.{places}f}" if places is not None else f"{value:,f}"
    if "." in shown:
        shown = shown.rstrip("0").rstrip(".")
    return shown if english else shown.replace(",", "\u202f").replace(".", ",")


def period_range(scope: InsightsRequest, records: list[Record]) -> list[str]:
    if scope.periods:
        return sorted(scope.periods, key=period_key)
    periods = sorted({record.period for record in records}, key=period_key)
    if periods:
        return periods
    return [f"Q{scope.quarter} {scope.year}" if scope.quarter else f"FY{scope.year}"]


@dataclass(frozen=True)
class ReportSection:
    title: tuple[str, str]
    data: PreparedData


@dataclass
class ReportData:
    scope: InsightsRequest
    primary: PreparedData
    generated_at: datetime
    trace_id: str
    global_scope: bool = False
    supplements: list[ReportSection] = field(default_factory=list)
    traces: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def english(self) -> bool:
        return self.scope.language == "en"

    @property
    def periods(self) -> list[str]:
        return period_range(self.scope, self.primary.collection.records)

    @property
    def period_title(self) -> str:
        selected = [period_label(p, self.english) for p in self.periods]
        if self.scope.periods and len(selected) > 1:
            return " · ".join(selected)
        return " – ".join((selected[0], selected[-1])) if len(selected) > 1 else selected[0]

    @property
    def bank_title(self) -> str:
        return " · ".join(ENTITIES[bank][0] for bank in self.scope.banks)

    @property
    def documented_metrics(self) -> set[str]:
        return {row.metric for row in self.primary.collection.records if row.value is not None}

    def groq_coverage(self, result: InsightsResult) -> set[str]:
        paragraphs = [*result.narrative, *(paragraph for chart in result.chart_narratives.values() for paragraph in chart)]
        cited = {fact_id for paragraph in paragraphs for fact_id in paragraph.fact_ids}
        return {item.metric for item in result.insights if item.fact_id in cited} & self.documented_metrics

    @property
    def sources(self) -> list[Source]:
        records = self.primary.collection.records + [
            record for item in self.supplements for record in item.data.collection.records
        ]
        return list(dict.fromkeys(source for record in records for source in record.sources))

    def filename(self, output: Output) -> str:
        start, *rest = self.periods
        selected = self.periods if self.scope.periods else [start, rest[-1]] if rest else [start]
        periods = "-".join(selected).replace(" ", "")
        extension = "pdf" if output.endswith("-pdf") else output
        label = {"full-pdf": "rapport-financier", "global-pdf": "rapport-global",
                 "ai-pdf": "analyses-ia", "xlsx": "donnees", "csv": "donnees"}[output]
        if self.english:
            label = {"full-pdf": "financial-report", "global-pdf": "global-report",
                     "ai-pdf": "ai-insights", "xlsx": "financial-data", "csv": "financial-data"}[output]
        return f"DuoMind-{label}-{'-'.join(self.scope.banks)}-{periods}.{extension}"


@dataclass(frozen=True)
class ReportArtifact:
    content: bytes
    filename: str
    media_type: str
    trace_id: str
    status: str
