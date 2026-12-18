"""AnalystEngine : orchestre Planner -> Extraction -> Calcul -> Comparaison -> Graphiques -> Audit -> Rapport.

Garanties :
- chaque chiffre affiché provient d'un fait publié (iXBRL / companyfacts) ou d'un calcul Python
  dont la formule et les entrées sont affichées ; aucun LLM ne produit de nombre ;
- tout fait absent, ambigu ou conflictuel est signalé (jamais remplacé par une estimation) ;
- l'audit final vérifie traçabilité, unités, périodes, cohérence du bilan et nombres du rapport.
"""
from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path
from typing import Callable

from .catalog import DERIVED_BY_KEY, ENTITIES, METRICS, YEARS, Metric
from .comparability import RATIOS, evaluate
from .format import chart_number, fmt_pct_change, fmt_points, fmt_points_abs, fmt_value
from .planner import Plan, plan_question
from .sources import (CompanyFactsSource, FactResult, LocalXbrlSource, RatiosReference, Unavailable)
from .xbrl import looks_like_ixbrl
from .wfc_balance import ACCESSION as WFC_BALANCE_ACCESSION, read_balance as read_wfc_balance

FILE_LEVEL_CODES = {"NO_LOCAL_FILING", "NOT_IXBRL", "FILING_PERIOD_MISMATCH"}
PLAUSIBLE = {  # (min, max) en unité d'affichage ; hors bornes => signalé, jamais corrigé
    "efficiency_ratio": (10, 150), "roe": (-50, 60), "roa": (-5, 5), "equity_to_assets": (0, 40),
    "nii_share": (-20, 100), "cet1": (5, 30), "nim": (0, 8),
}
BALANCE_TOLERANCE = Decimal("0.015")
CHART_LIMIT = 6


class AnalystEngine:
    def __init__(self, backend_root: Path, cache_dir: Path | None = None, companyfacts_loader: Callable | None = None,
                 research_hook: Callable | None = None):
        self.root = Path(backend_root)
        self.local = LocalXbrlSource(self.root, cache_dir)
        self.cf = CompanyFactsSource(companyfacts_loader) if companyfacts_loader else None
        self.ratios = RatiosReference(self.root)
        self.research_hook = research_hook

    # ------------------------------------------------------------------ extraction
    def _base(self, ticker: str, period: tuple, metric: Metric) -> FactResult:
        """period = ("FY", année) ou ("Q", année, trimestre)."""
        if metric.kind == "ratio_ref":
            if period[0] != "FY":
                raise Unavailable("NOT_SUPPORTED_QUARTERLY", "NIM/CET1 : ratios annuels uniquement")
            return self.ratios.annual(ticker, period[1], metric)
        if period[0] == "Q":
            if self.cf is None:
                missing = Unavailable("QUARTERLY_SOURCE_UNAVAILABLE", "Source Company Facts indisponible.")
            else:
                try:
                    return self.cf.quarter(ticker, period[1], period[2], metric)
                except Unavailable as exc:
                    if exc.code not in {"NOT_REPORTED", "SEC_UNREACHABLE", "QUARTERLY_SOURCE_UNAVAILABLE"}:
                        raise
                    missing = exc
            # The shared local reader accepts only the same single configured concept.
            from quarterly import CONCEPTS
            from quarterly_documents import ROOT as LOCAL_ROOT
            from .quarterly_local import exact_quarter
            configured = CONCEPTS.get(metric.key)
            if (self.root.resolve() == LOCAL_ROOT.resolve() and configured and metric.unit == "USD"
                and metric.concepts == (f"us-gaap:{configured}",) and period[2] in (1, 2, 3)):
                local = exact_quarter(ticker, period[1], period[2], metric.concepts[0], metric.kind)
                if local:
                    source = {**local["sources"][0], "doc_type": "10-Q"}
                    return FactResult(metric.key, ticker, f"Q{period[2]} {period[1]}", Decimal(local["value"]), "USD",
                                      local["period_start"], local["period_end"], "reported_xbrl", source,
                                      [local["warning"]], "reported")
            raise missing
        try:
            return self.local.annual(ticker, period[1], metric)
        except Unavailable as exc:
            if exc.code in FILE_LEVEL_CODES and self.cf is not None:
                result = self.cf.annual(ticker, period[1], metric)
                result.warnings.append(f"Rapport local non exploitable ({exc.code}) : valeur issue de SEC companyfacts.")
                return result
            raise

    def _prior(self, ticker: str, period: tuple, metric: Metric) -> FactResult:
        if period[0] != "FY":
            raise Unavailable("NOT_SUPPORTED_QUARTERLY", "Moyennes (ROA/ROE) non calculées sur un trimestre")
        try:
            return self.local.prior_instant(ticker, period[1], metric)
        except Unavailable as exc:
            if exc.code in FILE_LEVEL_CODES and self.cf is not None:
                return self.cf.annual(ticker, period[1] - 1, metric)
            raise

    # ------------------------------------------------------------------ pipeline
    def answer(self, question: str, bank: str | None = None, year: int | None = None,
               include_research: bool | None = None) -> dict:
        return self.answer_plan(plan_question(question, bank, year), include_research)

    def answer_plan(self, plan: Plan, include_research: bool | None = None) -> dict:
        trace: list[dict] = []
        trace.append({"agent": "PlannerAgent", "status": "clarification_needed" if plan.clarification else "done",
                      "detail": plan.clarification or f"{len(plan.tickers)} entité(s), {len(plan.metrics)} métrique(s), "
                                                      f"intention « {plan.intent} »"})
        if plan.clarification:
            return self._envelope("clarification_needed", plan, trace, narrative=plan.clarification)

        periods = ([("Q", y, q) for y, q in plan.quarters] if plan.periodicity == "quarterly"
                   else [("FY", y) for y in plan.years])
        evidence: dict[str, dict] = {}
        ev_index: dict[tuple, str] = {}
        issues: list[str] = []
        cells: dict[tuple[str, str, str], dict] = {}     # (métrique, ticker, période) -> cellule

        def register(res: FactResult) -> str:
            src = res.source
            key = (res.ticker, res.metric, res.period, src.get("concept"), src.get("accession_number"),
                   src.get("fact_id"), res.method)
            if key not in ev_index:
                eid = f"E{len(ev_index) + 1}"
                ev_index[key] = eid
                m = METRICS[res.metric]
                evidence[eid] = {
                    "id": eid, "ticker": res.ticker, "metric": res.metric, "metric_label": m.label,
                    "period": res.period, "period_start": res.period_start, "period_end": res.period_end,
                    "value": str(res.value), "display": fmt_value(res.unit, res.value, ratio_ref=m.kind == "ratio_ref"),
                    "display_exact": fmt_value(res.unit, res.value, exact=True),
                    "unit": res.unit, "method": res.method, "confidence": res.confidence,
                    "warnings": list(res.warnings), **{k: src.get(k) for k in (
                        "concept", "document", "doc_type", "accession_number", "official_url", "sha256",
                        "fact_id", "context_id", "decimals", "form", "excerpt", "filed", "quality_status") if src.get(k) is not None}}
            return ev_index[key]

        # --- ExtractionAgent + CalculationAgent
        n_ok = n_missing = 0
        for key in plan.metrics:
            metric = METRICS[key]
            for ticker in plan.tickers:
                for period in periods:
                    label = f"FY{period[1]}" if period[0] == "FY" else f"Q{period[2]} {period[1]}"
                    try:
                        if key in DERIVED_BY_KEY:
                            cell = self._derive(DERIVED_BY_KEY[key], ticker, period, register)
                        else:
                            res = self._base(ticker, period, metric)
                            cell = self._cell(metric, res, [register(res)])
                        n_ok += 1
                    except Unavailable as exc:
                        cell = {"status": "missing", "code": exc.code, "reason": exc.detail}
                        issues.append(f"{ticker} {label} — {metric.label} : {exc.detail}")
                        n_missing += 1
                    cell.update({"metric": key, "ticker": ticker, "period": label})
                    cells[(key, ticker, label)] = cell
        trace.append({"agent": "ExtractionAgent", "status": "done" if n_ok else "no_data",
                      "detail": f"{n_ok} valeur(s) extraite(s), {n_missing} indisponible(s)"})
        trace.append({"agent": "CalculationAgent", "status": "done",
                      "detail": f"{sum(1 for k in plan.metrics if k in DERIVED_BY_KEY)} métrique(s) dérivée(s) "
                                f"calculée(s) en Python (Decimal)"})
        if not n_ok:
            return self._envelope("no_data", plan, trace, issues=issues,
                                  narrative="Aucune valeur exploitable pour cette demande.", cells=cells)

        # --- ComparisonAgent
        labels = [f"FY{p[1]}" if p[0] == "FY" else f"Q{p[2]} {p[1]}" for p in periods]
        decisions = self._ratio_decisions(plan, cells, labels)
        for d in decisions:
            if not d['allowed']:
                issues.append(f"{d['metric'].upper()} {d['target']} : comparaison bloquée. {d['reason']}")
        comparisons, trends = self._compare(plan, cells, labels, decisions), self._trends(plan, cells, labels, decisions)
        trace.append({"agent": "ComparisonAgent", "status": "done",
                      "detail": f"{len(comparisons)} classement(s), {len(trends)} série(s) temporelle(s)"})

        # --- ChartAgent
        charts = self._charts(plan, cells, labels, comparisons, trends, decisions)
        trace.append({"agent": "ChartAgent", "status": "done", "detail": f"{len(charts)} graphique(s)"})

        # --- Narrative (déterministe) puis AuditAgent
        narrative = self._narrative(plan, cells, labels, comparisons, trends, evidence, issues)
        checks = self._audit(plan, cells, labels, comparisons, trends, evidence, narrative, issues)
        if decisions:
            blocked = [d for d in decisions if not d['allowed']]
            checks.append({'name': 'comparabilité ratios', 'passed': None if blocked else True,
                           'detail': ('Comparaison bloquée : preuves de comparabilité insuffisantes ou incompatibles.'
                                      if blocked else 'Profils documentaires revus et compatibles ; pas de certification indépendante.')})
        failed = [c for c in checks if c["passed"] is False]
        unverified = [c for c in checks if c["passed"] is None and not c["detail"].startswith("Non applicable")]
        passed_count = sum(c["passed"] is True for c in checks)
        checked_count = sum(c["passed"] is not None for c in checks)
        trace.append({"agent": "AuditAgent", "status": "issues_found" if failed else "partial" if unverified else "passed",
                      "detail": f"{passed_count}/{checked_count} contrôles réalisés et réussis ; "
                                f"{len(unverified)} contrôle(s) non vérifié(s)"})

        qualitative = None
        if (plan.qualitative if include_research is None else include_research) and self.research_hook:
            qualitative = self._qualitative(plan, trace)

        status = "ok" if not failed and not n_missing and not unverified and all(d['allowed'] for d in decisions) else "partial"
        return self._envelope(status, plan, trace, issues=issues, cells=cells, comparisons=comparisons,
                              trends=trends, charts=charts, evidence=evidence, narrative=narrative,
                              checks=checks, qualitative=qualitative, comparability=decisions)

    # ------------------------------------------------------------------ cellules
    @staticmethod
    def _cell(metric: Metric, res: FactResult, evidence_ids: list[str], formula: str | None = None,
              inputs: list[dict] | None = None) -> dict:
        ratio_ref = metric.kind == "ratio_ref"
        cell = {"status": "ok", "value": str(res.value), "value_number": float(res.value), "unit": res.unit,
                "display": fmt_value(res.unit, res.value, ratio_ref=ratio_ref),
                "display_exact": fmt_value(res.unit, res.value, exact=True) if res.unit == "USD" else None,
                "evidence": evidence_ids, "method": res.method, "confidence": res.confidence,
                "period_end": res.period_end, "warnings": list(res.warnings), "_decimal": res.value}
        if ratio_ref:
            cell['comparison_basis'] = res.source.get('comparison_basis')
            cell['comparison_source'] = {'document': res.source.get('document'), 'sha256': res.source.get('sha256'),
                                         'proof_verified': res.source.get('comparison_proof_verified') is True}
        if formula:
            cell["formula"], cell["inputs"] = formula, inputs or []
        return cell

    def _derive(self, spec, ticker: str, period: tuple, register) -> dict:
        values: dict[str, Decimal] = {}
        inputs, evidence_ids, warnings = [], [], []
        for key, mode in spec.inputs:
            metric = METRICS[key]
            res = self._base(ticker, period, metric)
            ids = [register(res)]
            warnings += res.warnings
            value = res.value
            if mode == "average":
                prior = self._prior(ticker, period, metric)
                ids.append(register(prior))
                value = (res.value + prior.value) / 2
                inputs.append({"metric": key, "mode": "moyenne début/fin", "end": str(res.value),
                               "start": str(prior.value), "evidence": ids})
            else:
                inputs.append({"metric": key, "mode": "valeur de la période", "value": str(res.value), "evidence": ids})
            values[key] = value
            evidence_ids += ids
        result = spec.compute(values)
        if result is None:
            raise Unavailable("CANNOT_COMPUTE", f"{spec.metric.label} : dénominateur nul ou entrée manquante")
        fr = FactResult(spec.metric.key, ticker, "", result, spec.metric.unit, None, "", "derived",
                        confidence="derived")
        fr.warnings = warnings
        cell = self._cell(spec.metric, fr, sorted(set(evidence_ids), key=lambda e: int(e[1:])), spec.formula, inputs)
        if spec.metric.note:
            cell["warnings"].append(spec.metric.note)
        return cell

    def _balance_sanity(self, ticker: str, fy: int) -> tuple[bool, str] | None:
        if (ticker, fy) == ("WFC", 2024):
            proof = read_wfc_balance(self.root)
            if proof:
                assets, liabilities, equity = proof
                gap = assets - liabilities - equity
                return (assets > 0 and gap == 0,
                        f"WFC FY2024 · Écart actifs − passifs − capitaux propres consolidés : {gap:f} USD · "
                        f"Dépôt {WFC_BALANCE_ACCESSION}, EX-13 et contexte du 10-K")
        try:
            a = self.local.annual(ticker, fy, METRICS["total_assets"]).value
            liab = self.local.annual(ticker, fy, METRICS["total_liabilities"]).value
            eq = self.local.annual(ticker, fy, METRICS["shareholders_equity"]).value
        except Unavailable:
            return None
        gap = abs(a - liab - eq) / a if a else Decimal(1)
        return gap <= BALANCE_TOLERANCE, f"{ticker} FY{fy} : écart actifs − passifs − capitaux propres = {gap * 100:.2f} % des actifs"

    # ------------------------------------------------------------------ comparaison
    def _ratio_decisions(self, plan, cells, labels):
        decisions = []
        for metric in (key for key in plan.metrics if key in RATIOS):
            if len(plan.tickers) > 1:
                for label in labels:
                    selected = [cells.get((metric, t, label), {'status': 'missing'}) for t in plan.tickers]
                    decisions.append({**evaluate(metric, selected), 'kind': 'banks', 'target': label})
            if len(labels) > 1:
                for ticker in plan.tickers:
                    selected = [cells.get((metric, ticker, label), {'status': 'missing'}) for label in labels]
                    decisions.append({**evaluate(metric, selected, temporal=True), 'kind': 'time', 'target': ticker})
        return decisions

    def _compare(self, plan: Plan, cells: dict, labels: list[str], decisions=None) -> list[dict]:
        decisions = decisions if decisions is not None else self._ratio_decisions(plan, cells, labels)
        out = []
        for key in plan.metrics:
            metric = METRICS[key]
            for label in labels:
                if key in RATIOS and not any(d['metric'] == key and d['kind'] == 'banks' and d['target'] == label and d['allowed'] for d in decisions):
                    continue
                ok = [cells[(key, t, label)] | {"ticker": t} for t in plan.tickers
                      if cells.get((key, t, label), {}).get("status") == "ok"]
                if len(ok) < 2:
                    continue
                # Meilleur d'abord : plus haut si « plus haut = mieux » (ou neutre), plus bas sinon.
                ranked = sorted(ok, key=lambda c: c["_decimal"], reverse=metric.direction != -1)
                best = ranked[0]["ticker"] if metric.direction else None
                leader = ranked[0]
                gaps = []
                for other in ranked[1:]:
                    delta = abs(leader["_decimal"] - other["_decimal"])
                    if metric.unit == "pct":
                        gaps.append({"vs": other["ticker"], "delta": str(delta), "delta_display": fmt_points_abs(delta)})
                    else:
                        pct = (delta / abs(other["_decimal"]) * 100) if other["_decimal"] != 0 else None
                        gaps.append({"vs": other["ticker"], "delta": str(delta),
                                     "delta_display": fmt_value(metric.unit, delta),
                                     "pct_vs": None if pct is None else str(pct),
                                     "pct_display": None if pct is None else fmt_pct_change(pct)})
                out.append({"metric": key, "label": metric.label, "period": label, "unit": metric.unit,
                            "ranking": [{"rank": i + 1, "ticker": c["ticker"], "display": c["display"],
                                         "value": c["value"], "evidence": c["evidence"]} for i, c in enumerate(ranked)],
                            "leader": leader["ticker"], "best": best, "direction": metric.direction, "gaps": gaps})
        return out

    def _trends(self, plan: Plan, cells: dict, labels: list[str], decisions=None) -> list[dict]:
        decisions = decisions if decisions is not None else self._ratio_decisions(plan, cells, labels)
        if len(labels) < 2:
            return []
        out = []
        for key in plan.metrics:
            metric = METRICS[key]
            for t in plan.tickers:
                if key in RATIOS and not any(d['metric'] == key and d['kind'] == 'time' and d['target'] == t and d['allowed'] for d in decisions):
                    continue
                pts = [(l, cells[(key, t, l)]) for l in labels if cells.get((key, t, l), {}).get("status") == "ok"]
                if len(pts) < 2:
                    continue
                changes = []
                for (l0, c0), (l1, c1) in zip(pts, pts[1:]):
                    d0, d1 = c0["_decimal"], c1["_decimal"]
                    if metric.unit == "pct":
                        diff = d1 - d0
                        changes.append({"from": l0, "to": l1, "display": fmt_points(diff), "value": str(diff), "kind": "points"})
                    elif d0 != 0:
                        diff = (d1 - d0) / abs(d0) * 100
                        changes.append({"from": l0, "to": l1, "display": fmt_pct_change(diff), "value": str(diff), "kind": "percent"})
                cagr = None
                first, last = pts[0], pts[-1]
                if (metric.unit != "pct" and plan.periodicity == "annual" and first[1]["_decimal"] > 0
                        and last[1]["_decimal"] > 0):
                    years = int(last[0][2:]) - int(first[0][2:])
                    if years >= 2:
                        rate = ((last[1]["_decimal"] / first[1]["_decimal"]) ** (Decimal(1) / Decimal(years)) - 1) * 100
                        cagr = {"from": first[0], "to": last[0], "years": years, "value": str(rate),
                                "display": fmt_pct_change(rate)}
                total = None
                if metric.unit != "pct" and first[1]["_decimal"] != 0:
                    tot = (last[1]["_decimal"] - first[1]["_decimal"]) / abs(first[1]["_decimal"]) * 100
                    total = {"from": first[0], "to": last[0], "value": str(tot), "display": fmt_pct_change(tot)}
                out.append({"metric": key, "label": metric.label, "ticker": t, "unit": metric.unit,
                            "points": [{"period": l, "display": c["display"], "value": c["value"],
                                        "evidence": c["evidence"]} for l, c in pts],
                            "changes": changes, "cagr": cagr, "total_change": total})
        return out

    # ------------------------------------------------------------------ graphiques
    def _charts(self, plan, cells, labels, comparisons, trends, decisions=None) -> list[dict]:
        decisions = decisions if decisions is not None else self._ratio_decisions(plan, cells, labels)
        charts: list[dict] = []
        for key in plan.metrics:
            if key in RATIOS and any(d['metric'] == key and not d['allowed'] for d in decisions):
                continue
            metric = METRICS[key]
            unit_label = {"USD": "Md$", "USD/share": "$ par action", "pct": "%"}[metric.unit]
            if len(labels) == 1 and len(plan.tickers) > 1:
                pts = [(t, cells.get((key, t, labels[0]))) for t in plan.tickers]
                pts = [(t, c) for t, c in pts if c and c["status"] == "ok"]
                if len(pts) >= 2:
                    charts.append({"id": f"bar_{key}", "type": "bar", "title": f"{metric.label} — {labels[0]}",
                                   "unit": unit_label, "categories": [t for t, _ in pts],
                                   "series": [{"name": metric.label, "data": [chart_number(c["unit"] if c["unit"] != "USD/share" else "USD/share", c["_decimal"]) for _, c in pts]}],
                                   "evidence": sorted({e for _, c in pts for e in c["evidence"]}, key=lambda e: int(e[1:]))})
            elif len(labels) > 1:
                series = []
                for t in plan.tickers:
                    row = [cells.get((key, t, l)) for l in labels]
                    if sum(1 for c in row if c and c["status"] == "ok") >= 2:
                        series.append({"name": t, "data": [chart_number(c["unit"], c["_decimal"]) if c and c["status"] == "ok" else None
                                                           for c in row],
                                       "evidence": sorted({e for c in row if c and c["status"] == "ok" for e in c["evidence"]},
                                                          key=lambda e: int(e[1:]))})
                if series:
                    charts.append({"id": f"line_{key}", "type": "line", "title": f"{metric.label} — {labels[0]} à {labels[-1]}",
                                   "unit": unit_label, "categories": labels, "series": series})
        return charts[:CHART_LIMIT]

    # ------------------------------------------------------------------ rapport
    def _narrative(self, plan, cells, labels, comparisons, trends, evidence, issues) -> str:
        names = ", ".join(plan.tickers)
        span = labels[0] if len(labels) == 1 else f"{labels[0]} → {labels[-1]}"
        lines = [f"**Analyse financière — {names} · {span}**"]
        lines += [f"_{a}_" for a in plan.assumptions]
        comp_by = {(c["metric"], c["period"]): c for c in comparisons}
        trend_by: dict[str, list[dict]] = {}
        for t in trends:
            trend_by.setdefault(t["metric"], []).append(t)
        notes_done: set[str] = set()
        for key in plan.metrics:
            metric = METRICS[key]
            block = []
            for label in labels:
                vals = [cells[(key, t, label)] | {"ticker": t} for t in plan.tickers
                        if cells.get((key, t, label), {}).get("status") == "ok"]
                if not vals:
                    continue
                if len(labels) == 1 or (key in RATIOS and key not in trend_by):
                    parts = " ; ".join(f"{v['ticker']} {v['display']} " + self._refs(v["evidence"]) for v in vals)
                    block.append(f"{label} : {parts}.")
                comp = comp_by.get((key, label))
                if comp and len(labels) == 1:
                    arrow = " > " if metric.direction != -1 else " < "
                    order = "du plus haut au plus bas" if metric.direction != -1 else "du plus bas (favorable) au plus haut"
                    block.append("Classement (" + order + ") : " + arrow.join(r["ticker"] for r in comp["ranking"]) + ".")
                    for gap in comp["gaps"][:3]:
                        extra = f" ({gap['pct_display']})" if gap.get("pct_display") else ""
                        if metric.direction == -1:
                            block.append(f"{comp['leader']} est inférieur à {gap['vs']} de {gap['delta_display']}{extra} (plus favorable).")
                        elif metric.direction == 1:
                            block.append(f"{comp['leader']} devance {gap['vs']} de {gap['delta_display']}{extra}.")
                        else:
                            block.append(f"{comp['leader']} est supérieur à {gap['vs']} de {gap['delta_display']}{extra}.")
            for tr in trend_by.get(key, []):
                seq = " → ".join(f"{p['period']} {p['display']}" for p in tr["points"])
                tail = ""
                if tr["total_change"]:
                    tail += f" Variation {tr['total_change']['from']}→{tr['total_change']['to']} : {tr['total_change']['display']}"
                    tail += f" (TCAC {tr['cagr']['display']}/an)." if tr["cagr"] else "."
                elif tr["changes"] and tr["changes"][-1]["kind"] == "points":
                    tail += f" Variation sur la période : {fmt_points(sum((Decimal(c['value']) for c in tr['changes']), Decimal(0)))}."
                refs = self._refs({e for p in tr["points"] for e in p["evidence"]})
                block.append(f"{tr['ticker']} : {seq}.{tail} {refs}".strip())
            if block:
                lines.append("")
                lines.append(f"**{metric.label}**")
                lines += block
                if metric.note and key not in notes_done:
                    lines.append(f"Note : {metric.note}")
                    notes_done.add(key)
        extra_warn = sorted({w for c in cells.values() if c.get("status") == "ok" for w in c.get("warnings", [])
                             if w not in {m.note for m in METRICS.values()}})
        if extra_warn:
            lines.append("")
            lines.append("**Points d'attention**")
            lines += [f"- {w}" for w in extra_warn[:8]]
        if issues:
            lines.append("")
            lines.append("**Points à examiner et données indisponibles**")
            lines += [f"- {i}" for i in issues[:12]]
        return "\n".join(lines)

    # ------------------------------------------------------------------ audit
    def _audit(self, plan, cells, labels, comparisons, trends, evidence, narrative, issues) -> list[dict]:
        checks: list[dict] = []

        def add(name: str, passed: bool | None, detail: str):
            checks.append({"name": name, "passed": passed, "detail": detail})

        ok_cells = [c for c in cells.values() if c.get("status") == "ok"]
        untraceable = [c["metric"] + "/" + c["ticker"] for c in ok_cells
                       if not c["evidence"] or not all(evidence[e].get("concept") or evidence[e].get("excerpt") or
                                                       evidence[e]["method"] == "derived_q4" for e in c["evidence"])]
        add("traçabilité", not untraceable, "Chaque valeur renvoie à un concept/une source publiée"
            if not untraceable else f"Sans source : {', '.join(untraceable)}")
        no_hash = [e["id"] for e in evidence.values() if e["method"] == "reported_xbrl" and not e.get("sha256")]
        add("empreinte des rapports", not no_hash, "SHA-256 déclaré pour chaque fait iXBRL (pas une ré-vérification indépendante)"
            if not no_hash else f"SHA-256 manquant : {no_hash}")
        bad_unit = [f"{c['metric']} {c['period']}" for c in comparisons
                    if len({cells[(c['metric'], r['ticker'], c['period'])]['unit'] for r in c['ranking']}) > 1]
        add("unités comparables", not bad_unit, "Même unité dans chaque comparaison" if not bad_unit else str(bad_unit))
        misaligned = []
        for c in comparisons:
            ends = {cells[(c["metric"], r["ticker"], c["period"])]["period_end"] for r in c["ranking"]
                    if cells[(c["metric"], r["ticker"], c["period"])].get("period_end")}
            if len({e[:4] for e in ends}) > 1:
                misaligned.append(f"{c['metric']} {c['period']} : {sorted(ends)}")
        add("périodes alignées", not misaligned, "Mêmes exercices comparés" if not misaligned else "; ".join(misaligned))
        odd = []
        for c in ok_cells:
            bounds = PLAUSIBLE.get(c["metric"])
            if bounds and not bounds[0] <= c["_decimal"] <= bounds[1]:
                odd.append(f"{c['ticker']} {c['period']} {METRICS[c['metric']].label} = {c['display']}")
        add("plausibilité", not odd, "Valeurs dans les bornes usuelles" if not odd else "Hors bornes : " + "; ".join(odd))
        balance, balance_skipped, balance_proofs = [], [], []
        if plan.periodicity == "annual":
            for t in plan.tickers:
                for y in plan.years:
                    r = self._balance_sanity(t, y)
                    if r is None:
                        balance_skipped.append(f"{t} FY{y}")
                    elif not r[0]:
                        balance.append(r[1])
                    elif (t, y) == ("WFC", 2024):
                        balance_proofs.append(r[1])
        if plan.periodicity != "annual":
            add("cohérence du bilan", None, "Non applicable à une question trimestrielle")
        elif balance:
            add("cohérence du bilan", False, "; ".join(balance))
        elif balance_skipped:
            add("cohérence du bilan", None, "Non testé pour : " + ", ".join(balance_skipped))
        else:
            detail = "Actifs = passifs + capitaux propres (±1,5 %) pour les rapports lus"
            add("cohérence du bilan", True, " · ".join([detail, *balance_proofs]))
        allowed = self._allowed_tokens(plan, cells, comparisons, trends, evidence) | self._number_tokens(" ".join(issues))
        stray = sorted(self._number_tokens(narrative) - allowed)
        add("nombres du rapport", not stray, "Tous les nombres du texte proviennent des tableaux calculés"
            if not stray else f"Nombres sans origine : {stray}")
        return checks

    @staticmethod
    def _refs(ids) -> str:
        """[E3][E4][E5][E6] -> [E3–E6] (plages de 3 identifiants consécutifs ou plus)."""
        nums = sorted({int(i[1:]) for i in ids})
        out, i = [], 0
        while i < len(nums):
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            out += [f"[E{nums[i]}–E{nums[j]}]"] if j - i >= 2 else [f"[E{n}]" for n in nums[i:j + 1]]
            i = j + 1
        return "".join(out)

    @staticmethod
    def _number_tokens(text: str) -> set[str]:
        text = re.sub(r"\[E\d+(?:–E\d+)?\]", " ", text)
        text = re.sub(r"\bFY\d{4}\b|\bQ\d\b", " ", text)
        return {t.replace("\u202f", "").replace(" ", "").replace(",", ".").lstrip("+-") for t in
                re.findall(r"(?<!\w)\d[\d\u202f]*(?:,\d+)?", text)}

    def _allowed_tokens(self, plan, cells, comparisons, trends, evidence) -> set[str]:
        sources: list[str] = []
        for c in cells.values():
            if c.get("status") == "ok":
                sources += [c["display"], *c.get("warnings", [])]
        for comp in comparisons:
            for r in comp["ranking"]:
                sources.append(r["display"])
            for g in comp["gaps"]:
                sources += [g["delta_display"], g.get("pct_display") or ""]
        for tr in trends:
            sources += [p["display"] for p in tr["points"]] + [c["display"] for c in tr["changes"]]
            sources += [x["display"] for x in (tr["cagr"], tr["total_change"]) if x]
            changes = [Decimal(c["value"]) for c in tr["changes"] if c["kind"] == "points"]
            if changes:
                sources.append(fmt_points(sum(changes, Decimal(0))))
        for e in evidence.values():
            sources += [e["display"], e["display_exact"], *e.get("warnings", [])]
        sources += plan.assumptions + [METRICS[k].note for k in plan.metrics] + [str(y) for y in plan.years]
        tokens = set()
        for s in sources:
            tokens |= self._number_tokens(s)
        return tokens

    # ------------------------------------------------------------------ divers
    def _qualitative(self, plan: Plan, trace: list[dict]) -> dict:
        try:
            out = self.research_hook(plan.question, plan.tickers[0] if len(plan.tickers) == 1 else None,
                                     plan.years[-1] if plan.years else None)
            trace.append({"agent": "ResearchAgent", "status": out.get("status", "done"),
                          "detail": "Contexte issu du RAG SEC ; consulter son statut et ses contrôles"})
            return {"status": out.get("status"), "answer": out.get("answer"), "sources": out.get("sources", []),
                    "warning": out.get("warning")}
        except Exception:  # noqa: BLE001 - le qualitatif est facultatif
            detail = "Recherche documentaire SEC indisponible."
            trace.append({"agent": "ResearchAgent", "status": "unavailable", "detail": detail})
            return {"status": "unavailable", "answer": None, "sources": [], "warning": detail}

    @staticmethod
    def _clean(cell: dict) -> dict:
        return {k: v for k, v in cell.items() if not k.startswith("_")}

    def _envelope(self, status, plan, trace, issues=None, cells=None, comparisons=None, trends=None, charts=None,
                  evidence=None, narrative="", checks=None, qualitative=None, comparability=None) -> dict:
        grouped: list[dict] = []
        if cells:
            for key in plan.metrics:
                m = METRICS[key]
                grouped.append({"metric": key, "label": m.label, "unit": m.unit, "note": m.note or None,
                                "cells": [self._clean(c) for (k, _, _), c in cells.items() if k == key]})
        return {"status": status, "question": plan.question, "plan": plan.to_dict(), "agent_trace": trace,
                "narrative": narrative, "results": grouped, "comparisons": comparisons or [],
                "trends": trends or [], "charts": charts or [], "comparability": comparability or [],
                "evidence": list((evidence or {}).values()), "issues": issues or [],
                "verification": {"passed": (False if any(c["passed"] is False for c in checks)
                                           else None if any(c["passed"] is None and not c["detail"].startswith("Non applicable")
                                                            for c in checks)
                                           else True) if checks else None,
                                 "checks": checks or []},
                "qualitative": qualitative,
                "disclaimer": ("Chiffres issus des rapports SEC (10-K/10-Q) ; calculs dérivés effectués en Python. "
                               "Outil d'analyse, pas un conseil en investissement.")}

    # ------------------------------------------------------------------ catalogue / état
    def catalog(self) -> dict:
        return {"banks": [{"ticker": t, "name": n} for t, (n, _) in ENTITIES.items()],
                "years": list(YEARS),
                "metrics": [{"key": k, "label": m.label, "kind": m.kind, "unit": m.unit, "note": m.note or None}
                            for k, m in METRICS.items()]}

    def status(self) -> dict:
        rows = []
        for t in ENTITIES:
            for y in YEARS:
                try:
                    filing = self.local._filing(t, y)
                    state = "ixbrl" if looks_like_ixbrl(filing.path) else "not_ixbrl"
                    rows.append({"ticker": t, "year": y, "state": state, "document": filing.path.name})
                except Unavailable as exc:
                    rows.append({"ticker": t, "year": y, "state": "missing", "document": None, "detail": exc.detail})
        return {"filings": rows, "quarterly_source": self.cf is not None,
                "ratios_dataset": self.ratios.path.is_file()}
