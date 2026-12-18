from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator, computed_field

from .provenance import provenance, utc_now

from duomind_analyst.catalog import ENTITIES, METRICS, OVERVIEW, YEARS
from quarterly import QUARTERLY_METRICS

if TYPE_CHECKING:
    from .report_data import Output, ReportData

View = Literal["snapshot", "annual_history", "quarterly_history", "advanced", "coverage",
               "regulatory", "published", "analyst", "executive"]
CORE = ("total_assets", "total_liabilities", "net_income")
VIEW_METRICS = {
    "snapshot": CORE, "annual_history": CORE, "quarterly_history": tuple(QUARTERLY_METRICS),
    "advanced": ("roa", "roe", "net_interest_income"), "coverage": ("nim", "cet1"),
    "regulatory": ("nim", "cet1"), "published": ("roa",), "analyst": tuple(METRICS),
}


class InsightsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view: View
    banks: list[str] = Field(min_length=1, max_length=6)
    metrics: list[str] = Field(default_factory=list, max_length=len(METRICS))
    year: int = Field(default=YEARS[-1], ge=YEARS[0], le=YEARS[-1])
    quarter: int | None = Field(default=None, ge=1, le=4)
    start_year: int | None = Field(default=None, ge=YEARS[0], le=YEARS[-1])
    end_year: int | None = Field(default=None, ge=YEARS[0], le=YEARS[-1])
    periods: list[str] = Field(default_factory=list, max_length=24)
    quarterly: bool = False
    language: Literal["fr", "en"] = "fr"
    regenerate: bool = False

    @model_validator(mode="after")
    def validate_scope(self):
        self.banks = [bank.strip().upper() for bank in self.banks]
        if any(bank not in ENTITIES for bank in self.banks) or len(set(self.banks)) != len(self.banks):
            raise ValueError("Choose distinct banks in the DuoMind catalogue.")
        if self.quarterly and self.view != "executive":
            raise ValueError("Quarterly coverage applies to executive summaries.")
        if self.view == "executive":
            supported = (*QUARTERLY_METRICS, "roa") if self.is_quarterly else tuple(METRICS)
        else:
            supported = tuple(QUARTERLY_METRICS) if self.view == "snapshot" and self.quarter else VIEW_METRICS[self.view]
        if not self.metrics:
            self.metrics = list(OVERVIEW if self.view == "analyst" else supported)
        if any(metric not in supported for metric in self.metrics) or len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Choose supported metrics for this view.")
        timed = self.view in {"annual_history", "quarterly_history", "analyst", "executive"}
        if (self.start_year is not None or self.end_year is not None) and not timed:
            raise ValueError("This view uses a single period.")
        if self.first_year > self.last_year:
            raise ValueError("The start year must precede or match the end year.")
        if self.view in {"snapshot", "annual_history", "quarterly_history", "advanced", "regulatory"} and len(self.banks) != 2:
            raise ValueError("This view compares two banks.")
        if self.quarter is not None and self.view not in {"snapshot", "published", "analyst", "executive"}:
            raise ValueError("A single quarter is unavailable for this view.")
        if self.view == "published" and self.quarter is None:
            raise ValueError("Choose the quarter of the published ratios.")
        if self.periods:
            valid = {f"FY{y}" for y in YEARS} | {f"Q{q} {y}" for y in YEARS for q in range(1, 5)}
            if (self.view not in {"analyst", "executive"} or (self.view == "analyst" and len(self.periods) > 6)
                    or not set(self.periods) <= valid or len(set(self.periods)) != len(self.periods)
                    or len({period[0] for period in self.periods}) != 1
                    or (self.quarterly and not self.periods[0].startswith("Q"))
                    or any(value is not None for value in (self.quarter, self.start_year, self.end_year))):
                raise ValueError("Choose distinct annual or quarterly analyst periods.")
        return self

    @property
    def is_quarterly(self) -> bool:
        return bool(self.quarterly or self.quarter or self.view == "quarterly_history"
                    or (self.periods and self.periods[0].startswith("Q")))

    def executive_scope(self) -> InsightsRequest:
        return InsightsRequest(view="executive", banks=self.banks, year=self.year, quarter=self.quarter,
                               start_year=self.start_year, end_year=self.end_year, periods=self.periods,
                               quarterly=self.is_quarterly, language=self.language)

    @property
    def first_year(self) -> int:
        return self.start_year or (YEARS[0] if self.view.endswith("history") else self.year)

    @property
    def last_year(self) -> int:
        return self.end_year or self.year


@dataclass(frozen=True)
class Source:
    bank: str
    accession: str | None
    url: str | None


@dataclass(frozen=True)
class Record:
    metric: str
    bank: str
    period: str
    value: Decimal | None
    unit: str
    status: str
    context: tuple = ()
    sources: tuple[Source, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Comparison:
    kind: Literal["gap", "trend", "qoq", "yoy"]
    first: Record
    second: Record
    difference: Decimal
    unit: str
    review_required: bool = False


@dataclass
class Collection:
    records: list[Record] = field(default_factory=list)
    comparisons: list[Comparison] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    blocked: bool = False
    reconciliation: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class PreparedData:
    collection: Collection
    quality: dict
    limits: list[str]
    trace: list[dict]


class FactRecord(BaseModel):
    bank: str
    period: str
    value: str
    unit: str
    quality: str
    sources: list[Source]


class Insight(BaseModel):
    fact_id: str
    text: str
    kind: Literal["level", "gap", "trend", "qoq", "yoy"]
    metric: str
    amount: str
    unit: str
    records: list[FactRecord]
    sources: list[Source]
    review_required: bool


class NarrativeParagraph(BaseModel):
    writer: str = "Python"
    topic: Literal["overview", "trend", "comparison", "watch", "conclusion"]
    text: str
    fact_ids: list[str]


class InsightsResult(BaseModel):
    status: Literal["validated", "not_validated", "unavailable", "insufficient_data"]
    origin: Literal["groq", "ollama", "deterministic", "none"]
    model: str
    reason: str | None = None
    insights: list[Insight] = Field(default_factory=list)
    narrative: list[NarrativeParagraph] = Field(default_factory=list)
    chart_narratives: dict[str, list[NarrativeParagraph]] = Field(default_factory=dict)
    chart_defaults: dict[str, list[Insight]] = Field(default_factory=dict)
    limits: list[str] = Field(default_factory=list)
    quality: dict = Field(default_factory=dict)
    hypotheses: list[str] = Field(default_factory=list)
    validation: dict
    trace: list[dict]
    cached: bool = False
    written_facts: dict[str, str] = Field(default_factory=dict)
    writing_provider: str | None = None
    peer_context: list[dict] = Field(default_factory=list)
    series_context: dict[str, list[dict]] = Field(default_factory=dict)
    generated_at: str = Field(default_factory=utc_now)
    refresh_reason: str | None = None
    coverage: dict | None = None

    @computed_field
    @property
    def provenance(self) -> dict:
        return provenance(self.origin, self.status, self.reason, self.cached, self.generated_at, self.refresh_reason,
                          self.writing_provider if any(p.writer != "Python" for p in self.narrative) else None)


    @computed_field
    @property
    def chart_provenance(self) -> dict:
        local = provenance("deterministic", self.status, self.reason, generated_at=self.generated_at)
        return {metric: provenance(self.origin, self.status, self.reason, self.cached, self.generated_at, self.refresh_reason,
                                   self.writing_provider if any(p.writer != "Python" for p in self.chart_narratives[metric]) else None)
                if self.chart_narratives.get(metric) else local
                for metric in self.chart_defaults.keys() | self.chart_narratives.keys()}


class ReportGenerationAgent(Protocol):
    """Render the scoped financial records and their validated insight bundle."""

    def generate(self, scope: InsightsRequest, result: InsightsResult | None, *,
                 data: ReportData, output: Output) -> bytes: ...
