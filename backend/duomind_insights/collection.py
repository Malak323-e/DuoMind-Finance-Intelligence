from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from itertools import combinations
from urllib.parse import urlsplit

from fastapi import HTTPException

from advanced_analytics import compare_advanced_banking
from api_controle_coherence_trimestrielle import reconciliation_quality
from api_couverture_nim_cet1 import get_ratio_coverage
from comparison import compare_selected_banks
from duomind_analyst.catalog import METRICS
from duomind_analyst.planner import Plan
from duomind_analyst.router import get_engine
from filing_discovery import BANKS
from history import get_financial_history
from quarterly import compare_quarterly, quarterly_history, quarterly_published_ratios
from regulatory_metrics import compare_regulatory_metrics

from .models import CORE, Collection, Comparison, InsightsRequest, Record, Source


def _number(value) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _source(bank: str, raw: dict | str) -> Source | None:
    data = raw if isinstance(raw, dict) else {"accession_number": raw}
    accession = data.get("accession_number")
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession or ""):
        accession = None
    url = data.get("official_url") or data.get("url")
    parsed = urlsplit(url) if url else None
    if not parsed or parsed.scheme != "https" or parsed.netloc not in {
        "www.sec.gov", "data.sec.gov", "investor.bankofamerica.com",
    }:
        url = f"https://www.sec.gov/Archives/edgar/data/{BANKS[bank]['cik']}/{accession.replace('-', '')}/" if accession else None
    return Source(bank, accession, url) if url else None


def _record(bank: str, period: str, metric: str, fact: dict | None,
            field: str = "value", *, unit: str | None = None, warning: str | None = None) -> Record:
    fact = fact or {}
    inputs = fact.get("sources") or ([fact["source"]] if fact.get("source") else [fact])
    sources = tuple(dict.fromkeys(source for raw in inputs if (source := _source(bank, raw))))
    value = _number(fact.get(field))
    status = fact.get("quality_status") or fact.get("status") or fact.get("method") or "available"
    warnings = tuple(dict.fromkeys(text for text in [warning, fact.get("warning"), *fact.get("warnings", [])] if text))
    return Record(metric, bank, period, value, unit or (METRICS[metric].unit if metric in METRICS else "USD"),
                  status if value is not None else status if status != "available" else "missing",
                  (fact.get("concept"), fact.get("period_start"), fact.get("period_end")), sources, warnings)


def _difference(out: Collection, kind, first: Record, second: Record, *, value=None, unit=None,
                review_required=False):
    if first.value is None or second.value is None or first.unit != second.unit:
        return
    delta = _number(value) if value is not None else second.value - first.value
    if delta is not None:
        out.comparisons.append(Comparison(kind, first, second, delta, unit or ("pp" if first.unit == "pct" else first.unit),
                                          review_required))


def _pairs(out: Collection, scope: InsightsRequest, period: str, rows: list[dict]):
    for row in rows:
        metric = row["metric"]
        if metric not in scope.metrics:
            continue
        regulatory = scope.view == "regulatory"
        result = []
        for bank, side in zip(scope.banks, ("bank_a", "bank_b")):
            raw = row.get(side)
            if raw and not regulatory:
                raw = {**raw, "period_start": raw.get("period_start", row.get("period_start")),
                       "period_end": raw.get("period_end", row.get("period_end"))}
            result.append(_record(bank, period, metric, raw, "value_pct" if regulatory else "value"))
        out.records.extend(result)
        if row.get("reason"):
            out.warnings.append(f"{metric}: {row['reason']}")
        comparability = row.get("comparability")
        if row["status"] != "available" or (comparability and not comparability["allowed"]):
            out.blocked = True
            if comparability:
                out.warnings.append(f"{metric}: {comparability['reason']}")
            continue
        provisional = row.get("comparison_quality") == "review_required"
        if provisional:
            out.warnings.append("Comparaison trimestrielle à vérifier selon les versions des dépôts.")
        _difference(out, "gap", result[1], result[0], review_required=provisional)


class DataCollectionAgent:
    async def collect(self, scope: InsightsRequest) -> Collection:
        match scope.view:
            case "snapshot":
                return await self.snapshot(scope)
            case "annual_history" | "quarterly_history":
                return await self.history(scope)
            case "advanced" | "regulatory":
                return await self.ratios(scope)
            case "coverage" | "published":
                return await asyncio.to_thread(self.reference, scope)
            case "analyst":
                return await asyncio.to_thread(self.analyst, scope)
            case "executive":
                if scope.is_quarterly:
                    return await self.executive_quarters(scope)
                return await self.executive_annual(scope)

    async def executive_annual(self, scope: InsightsRequest) -> Collection:
        metrics = [metric for metric in scope.metrics if metric in CORE]
        if len(scope.banks) != 2 or not metrics:
            return await asyncio.to_thread(self.analyst, scope)
        first, last = (min(scope.periods), max(scope.periods)) if scope.periods else (
            f"FY{scope.first_year}", f"FY{scope.last_year}")
        filters = {"banks": scope.banks, "metrics": metrics, "language": scope.language}
        if first == last:
            primary = self.snapshot(InsightsRequest(view="snapshot", year=int(first[-4:]), **filters))
        else:
            primary = self.history(InsightsRequest(view="annual_history", start_year=int(first[-4:]),
                                                   end_year=int(last[-4:]), **filters))
        remaining = [metric for metric in scope.metrics if metric not in CORE]
        if remaining:
            figures, supplementary = await asyncio.gather(
                primary, asyncio.to_thread(self.analyst, scope.model_copy(update={"metrics": remaining})))
            figures.records.extend(supplementary.records)
            figures.comparisons.extend(supplementary.comparisons)
            figures.warnings.extend(supplementary.warnings)
            figures.trace.extend(supplementary.trace)
            figures.blocked |= supplementary.blocked
        else:
            figures = await primary
        if scope.periods:
            periods = set(scope.periods)
            figures.records = [row for row in figures.records if row.period in periods]
            figures.comparisons = [pair for pair in figures.comparisons
                                   if {pair.first.period, pair.second.period} <= periods]
        return figures

    async def executive_quarters(self, scope: InsightsRequest) -> Collection:
        from quarterly import QUARTERLY_METRICS

        metrics = [metric for metric in scope.metrics if metric in QUARTERLY_METRICS]
        periods = set(scope.periods)
        first = min(int(period[-4:]) for period in periods) if periods else scope.first_year
        last = max(int(period[-4:]) for period in periods) if periods else scope.last_year
        if not periods:
            periods = {f"Q{q} {y}" for y in range(first, last + 1)
                       for q in ([scope.quarter] if scope.quarter else range(1, 5))}
        anchor, *others = scope.banks
        peers = others or [next(bank for bank in BANKS if bank != anchor)]
        parts = []
        if metrics:
            for peer in peers:
                pair = [anchor, peer]
                args = {"banks": pair, "metrics": metrics, "language": scope.language}
                if len(periods) == 1:
                    (period,) = periods
                    selected = InsightsRequest(view="snapshot", year=first, quarter=int(period[1]), **args)
                    part = await self.snapshot(selected)
                    if selected.quarter == 4:
                        await DataQualityAgent().review(selected, part)
                else:
                    selected = InsightsRequest(view="quarterly_history", start_year=first, end_year=last, **args)
                    part = await self.history(selected)
                parts.append(part)
        if "roa" in scope.metrics:
            for period in sorted(periods, key=lambda item: (item[-4:], item[1])):
                selected = InsightsRequest(view="published", banks=scope.banks, year=int(period[-4:]),
                                           quarter=int(period[1]), language=scope.language)
                parts.append(await asyncio.to_thread(self.reference, selected))
        records = {}
        changes = {}
        checks = {}
        out = Collection(blocked=any(part.blocked for part in parts) and len(scope.banks) > 1)
        for part in parts:
            out.warnings.extend(part.warnings)
            for row in part.records:
                if row.bank in scope.banks and row.period in periods:
                    records[row.metric, row.bank, row.period] = row
            for change in part.comparisons:
                a, b = change.first, change.second
                if {a.bank, b.bank} <= set(scope.banks) and {a.period, b.period} <= periods:
                    changes[change.kind, a.metric, a.bank, a.period, b.bank, b.period] = change
            for check in part.reconciliation:
                if check["bank"] in scope.banks:
                    checks[check["bank"]] = check
        out.records = list(records.values())
        out.comparisons = list(changes.values())
        out.reconciliation = list(checks.values())
        return out

    async def snapshot(self, scope: InsightsRequest) -> Collection:
        filters = (*scope.banks, scope.year)
        if scope.quarter:
            data = await compare_quarterly(*filters, scope.quarter)
            period = f"Q{scope.quarter} {scope.year}"
        else:
            data = await compare_selected_banks(*filters)
            period = f"FY{scope.year}"
        out = Collection(warnings=[data["note"]] if data.get("note") else [])
        _pairs(out, scope, period, data["comparison"])
        return out

    async def history(self, scope: InsightsRequest) -> Collection:
        is_quarterly = scope.view == "quarterly_history"
        load = quarterly_history if is_quarterly else get_financial_history
        datasets = await asyncio.gather(*(load(*scope.banks, metric, scope.first_year, scope.last_year)
                                          for metric in scope.metrics))
        out = Collection()
        for data in datasets:
            if data.get("warning"):
                out.warnings.append(data["warning"])
            series: dict[str, dict[tuple[int, int], Record]] = defaultdict(dict)
            for point in data["points"]:
                year, quarter = point["year"], point.get("quarter", 0)
                period = f"Q{quarter} {year}" if quarter else f"FY{year}"
                records = []
                for bank, side in zip(scope.banks, ("bank_a", "bank_b")):
                    record = _record(bank, period, data["metric"], point[side])
                    if not is_quarterly:
                        previous = series[bank].get((year - 1, 0))
                        if previous and previous.context[0] == record.context[0] and previous.sources and record.sources:
                            _difference(out, "trend", previous, record)
                    else:
                        # Reuse the existing period, concept, source and accounting-version control.
                        for kind, key in (("qoq", (year, quarter - 1) if quarter > 1 else (year - 1, 4)),
                                          ("yoy", (year - 1, quarter))):
                            change = point[f"{side}_{kind}"]
                            prior = series[bank].get(key)
                            if prior and change.get("status") in {"available", "review_required"}:
                                _difference(out, kind, prior, record, review_required=change["status"] == "review_required")
                                if change.get("reason") and change["reason"] not in out.warnings:
                                    out.warnings.append(change["reason"])
                    series[bank][(year, quarter)] = record
                    records.append(record)
                out.records.extend(records)
                if point.get("same_period_end") and records[0].context == records[1].context and all(r.sources for r in records):
                    _difference(out, "gap", records[1], records[0])
                elif not is_quarterly or (all(r.value is not None for r in records) and records[0].context != records[1].context):
                    out.blocked = True
        return out

    async def ratios(self, scope: InsightsRequest) -> Collection:
        period = f"FY{scope.year}"
        if scope.view == "regulatory":
            data = await compare_regulatory_metrics(*scope.banks, scope.year)
            out = Collection(warnings=[data["note"]])
            _pairs(out, scope, period, data["comparison"])
            return out
        data = await compare_advanced_banking(*scope.banks, scope.year)
        out = Collection(warnings=[data["methodology"]["caution"]])
        for metric in scope.metrics:
            key, field = ("nii", "value_usd") if metric == "net_interest_income" else (metric, "value_pct")
            records = []
            for bank, side in zip(scope.banks, ("bank_a", "bank_b")):
                fact = data[side]["metrics"][key]
                if fact and key != "nii":
                    fact = {**fact["numerator"], **fact, "sources": [
                        fact["numerator"], fact["opening_balance"], fact["closing_balance"],
                    ]}
                elif fact:
                    fact = {**fact["source"], **fact}
                records.append(_record(bank, period, metric, fact, field,
                                       warning=(fact or {}).get("method_note")))
            out.records.extend(records)
            if records[0].context == records[1].context and all(r.sources for r in records):
                _difference(out, "gap", records[1], records[0])
            else:
                out.blocked = True
        return out

    def reference(self, scope: InsightsRequest) -> Collection:
        out = Collection(blocked=len(scope.banks) > 1)
        if scope.view == "coverage":
            data = get_ratio_coverage(bank=None, year=scope.year, metric=None)
            out.warnings.append(data["warning"])
            for row in data["items"]:
                bank, metric = row["bank"], row["metric"].lower()
                if bank in scope.banks and metric in scope.metrics:
                    out.records.append(_record(bank, f"FY{scope.year}", metric, row, "value_pct",
                                               warning=row.get("quality_note")))
            return out
        for bank in scope.banks:
            data = quarterly_published_ratios(bank, scope.year, scope.quarter)
            available = {row["metric"]: row for row in data["ratios"]}
            for metric in scope.metrics:
                fact = available.get(metric)
                if fact:
                    out.warnings.extend(fact[key] for key in ("definition", "annualization") if fact.get(key))
                out.records.append(_record(bank, f"Q{scope.quarter} {scope.year}", metric, fact))
        return out

    def analyst(self, scope: InsightsRequest) -> Collection:
        periods = scope.periods or [f"Q{scope.quarter} {y}" if scope.quarter else f"FY{y}"
                                    for y in range(scope.first_year, scope.last_year + 1)]
        quarterly = periods[0].startswith("Q")
        years = sorted({int(period[-4:]) for period in periods})
        quarters = sorted((int(p[-4:]), int(p[1])) for p in periods) if quarterly else []
        intent = ("compare_trend" if len(scope.banks) > 1 else "trend") if len(periods) > 1 else (
            "compare" if len(scope.banks) > 1 else "single")
        plan = Plan("AI Financial Insights", scope.banks, scope.metrics, years, quarters,
                    "quarterly" if quarterly else "annual", intent)
        result = get_engine().answer_plan(plan, include_research=False)
        return self.from_analyst(result, quarterly)

    @staticmethod
    def from_analyst(result: dict, quarterly: bool) -> Collection:
        evidence = {item["id"]: item for item in result["evidence"]}
        out = Collection(trace=result["agent_trace"], warnings=result["issues"].copy())
        records = {}
        for block in result["results"]:
            for cell in block["cells"]:
                raw = {**cell, "sources": [evidence[eid] for eid in cell.get("evidence", [])]}
                raw["quality_status"] = cell.get("code") or next(
                    (item["quality_status"] for item in raw["sources"] if item.get("quality_status")), None)
                record = _record(cell["ticker"], cell["period"], block["metric"], raw, unit=block["unit"],
                                 warning=cell.get("reason"))
                records[record.metric, record.bank, record.period] = record
                out.records.append(record)
        out.blocked = any(not item["allowed"] for item in result["comparability"])
        for check in result["verification"]["checks"]:
            if check["passed"] is False:
                out.blocked = True
                out.warnings.append(check["detail"])
        if out.blocked and result["verification"]["passed"] is False:
            return out
        for comparison in result["comparisons"]:
            metric, period = comparison["metric"], comparison["period"]
            for one, two in combinations(comparison["ranking"], 2):
                first, second = (records[metric, ranking["ticker"], period] for ranking in (two, one))
                if not quarterly and first.sources and second.sources and first.context[2] == second.context[2]:
                    _difference(out, "gap", first, second)
        for trend in result["trends"]:
            metric, bank = trend["metric"], trend["ticker"]
            for change in trend["changes"]:
                first, second = (records[metric, bank, change[edge]] for edge in ("from", "to"))
                if not quarterly and first.sources and second.sources:
                    _difference(out, "trend", first, second, value=change["value"],
                                unit="pp" if change["kind"] == "points" else "relative_pct")
        return out


class DataQualityAgent:
    async def review(self, scope: InsightsRequest, data: Collection) -> dict:
        if scope.view == "snapshot" and scope.quarter == 4 and "net_income" in scope.metrics:
            await asyncio.gather(*(self._reconcile(bank, scope.year, data) for bank in scope.banks))
            data.reconciliation.sort(key=lambda item: scope.banks.index(item["bank"]))
            if any(check["review_required"] for check in data.reconciliation):
                data.comparisons = [row for row in data.comparisons if row.first.metric != "net_income"]
                data.blocked = True
        available = sum(record.value is not None for record in data.records)
        return {"available": available, "missing": len(data.records) - available,
                "comparisons_restricted": data.blocked, "reconciliation": data.reconciliation,
                "coverage": [{"bank": r.bank, "period": r.period, "metric": r.metric,
                              "status": r.status, "has_value": r.value is not None} for r in data.records]}

    async def _reconcile(self, bank: str, year: int, data: Collection) -> None:
        try:
            async with asyncio.timeout(6):
                result = await reconciliation_quality(bank, year)
        except (HTTPException, TimeoutError):
            data.reconciliation.append({"bank": bank, "status": "unavailable", "review_required": True})
            data.warnings.append(f"{bank}: rapprochement indisponible / reconciliation unavailable.")
            return
        quality = result["quality"]
        data.reconciliation.append({"bank": bank, "status": quality["status"],
                                    "review_required": quality["review_required"]})
        if quality["review_required"]:
            data.warnings.append(f"{bank}: {quality['explanation']}")
