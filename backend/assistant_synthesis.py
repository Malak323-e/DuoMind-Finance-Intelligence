"""Assemble the coordinator's tool results without generating financial claims."""
import re
from collections import defaultdict

from duomind_analyst.catalog import METRICS
from duomind_insights.provenance import provenance, utc_now
from duomind_insights.analysis import CATALOG_EN, SUBJECT_FR
from duomind_research.passages import fingerprint, matching_spans, near_duplicate, performance_phrases, ranked_spans
from duomind_research.risk_topics import RISK_TERMS, risk_facets, risk_phrases


_DRIVERS = {"noninterest income": "noninterest_income", "net interest income": "interest_income",
            "provision for credit losses": "credit_loss_provision", "noninterest expense": "noninterest_expense",
            "income tax expense": "income_tax_expense"}


def _financial(data: dict, namespace: str) -> list[dict]:
    if data.get("verification", {}).get("passed") is False:
        return []
    evidence = {e["id"]: e for e in data.get("evidence", [])}
    comparisons = {(c["metric"], c["period"]): c for c in data.get("comparisons", [])}
    decisions = {(d["metric"], d["target"]): d for d in data.get("comparability", []) if d.get("kind") == "banks"}
    rows = []
    for result in data.get("results", []):
        periods = {}
        for cell in result["cells"]:
            period = cell["period"]
            values = periods.setdefault(period, [])
            refs = [evidence.get(ref) for ref in cell.get("evidence", [])]
            if (cell["status"] != "ok" or not cell.get("display") or not refs or
                    any(not ref or ref["ticker"] != cell["ticker"] for ref in refs)):
                values.append({"bank": cell["ticker"], "status": "unavailable", "value": None, "reason": cell.get("reason"), "code": cell.get("code")})
                continue
            values.append({"bank": cell["ticker"], "status": "available", "display": cell["display"],
                           "value": cell.get("value"), "unit": result.get("unit"), "method": cell.get("method"), "references": [f"{namespace}-{r['id']}" for r in refs]})
        for period, values in periods.items():
            key = result["metric"], period
            row = {"metric": result["metric"], "label": result["label"], "period": period, "values": values}
            if len(values) > 1:
                by_bank = {v["bank"]: v for v in values if v["status"] == "available"}
                decision = decisions.get(key)
                comparison = comparisons.get(key)
                if decision and not decision["allowed"]:
                    row["comparison_status"] = "blocked"
                elif comparison and len(by_bank) == len(values) and {r["ticker"] for r in comparison["ranking"]} == set(by_bank):
                    row["comparison_status"] = "available"
                    ranking = comparison["ranking"]
                    if all(item.get("value") is not None for item in ranking):
                        first = ranking[0]["value"]
                        row["leaders"] = [item["ticker"] for item in ranking if item["value"] == first]
                        row["direction"] = comparison.get("direction")
                    row["differences"] = [{"first": comparison["leader"], "second": gap["vs"], "display": gap["delta_display"]}
                                          for gap in comparison["gaps"] if gap["vs"] in by_bank]
                else:
                    row["comparison_status"] = "insufficient"
            rows.append(row)
    return rows


def documentary_evidence(data: dict, scope: dict, namespace: str, question: str) -> dict:
    bank, year = scope["bank"], scope["year"]
    sources = {s["source_id"]: s for s in data.get("sources", [])
               if s.get("bank") == bank and s.get("year") == year and s.get("sha256")
               and (not scope.get("quarter") or s.get("quarter") == scope["quarter"])}
    status = data.get("status")
    verified = data.get("verification", {}).get("passed") is True and status in {
        "generated_grounded_checks_passed", "documentary_table_fact_checked"}
    category = scope.get("risk_category") or next((key for key, phrases in RISK_TERMS.items()
                                                   if question.casefold() in phrases), None)
    risk = risk_phrases(question, category)
    performance = performance_phrases(question) if not risk else ()
    focus = risk or performance
    level = "text_checked" if verified else "fallback" if status == "extractive_fallback" else "documentary"
    candidates = []
    if verified:
        for claim in data.get("claims", []):
            source = sources.get(claim["source_id"])
            quote = claim.get("evidence_quote")
            if source and quote and quote in source["excerpt"]:
                candidates.append((source, quote))
    elif status in {"documentary_retrieval", "extractive_fallback"}:
        for source in sources.values():
            if risk or (focus and data.get("plan", {}).get("rank_complete_passages")):
                spans = ((span.start, span.end) for span in ranked_spans(source["excerpt"], focus, risk=bool(risk), limit=900))
            else:
                spans = matching_spans(source["excerpt"], focus)
            for start, end in spans:
                candidates.append((source, source["excerpt"][start:end]))
    if performance:
        candidates.sort(key=lambda item: bool(re.search(r"\b(?:increased|decreased|driven by|reflecting|primarily due to)\b", item[1], re.I)),
                        reverse=True)
    excerpts, seen, facets, factors, topics = [], [], {}, [], {}
    for source, quote in candidates:
        key = fingerprint(quote)
        if any(near_duplicate(key, other) for other in seen):
            continue
        seen.append(key)
        reference = f"{namespace}-{source['source_id']}"
        excerpts.append({"reference": reference, "quote": quote, "url": source.get("official_url"),
                         "document": source["document"], "accession": source.get("accession_number")})
        if performance and re.match(r"Net income (?:increased|decreased)\b.*?\bdue to\b", quote, flags=re.I):
            for direction, label in re.findall(r"\b(increase|decrease) in (" + "|".join(_DRIVERS) + r")\b", quote.casefold()):
                factor = {"driver": _DRIVERS[label], "direction": direction, "reference": reference}
                if factor not in factors:
                    factors.append(factor)
        for facet in risk_facets(quote) if risk else ():
            if facet != "risk_description":
                facets.setdefault(facet, [])
                if reference not in facets[facet]:
                    facets[facet].append(reference)
        if risk:
            for topic, phrases in RISK_TERMS.items():
                if any(phrase in quote.casefold() for phrase in phrases):
                    references = topics.setdefault(topic, [])
                    if reference not in references:
                        references.append(reference)
        if len(excerpts) == 2:
            break
    return {"bank": bank, "year": year, "quarter": scope.get("quarter"),
            "level": level if excerpts else "unavailable", "facets": facets, "factors": factors,
            "topics": topics, "excerpts": excerpts,
            "income_driver_not_established": data.get("verification", {}).get("reason") == "NO_EXPLICIT_INCOME_DRIVER"}


def _english_value(display: str) -> str:
    number = re.sub(r"[\s\u00a0\u202f]+", "", display)
    match = re.fullmatch(r"([-−]?[\d,]+)(Md\$|M\$|\$|%)", number)
    if not match:
        return display
    amount, unit = match.groups()
    amount = amount.replace(",", ".")
    if unit == "%":
        return f"{amount}%"
    scale = {"Md$": " billion", "M$": " million", "$": ""}[unit]
    if amount.startswith(("-", "−")):
        return f"−${amount[1:]}{scale}"
    return f"${amount}{scale}"


def _financial_narrative(rows: list[dict], english: bool) -> list[dict]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["period"]].append(row)
    paragraphs = []
    for period, period_rows in grouped.items():
        leads = defaultdict(list)
        incomplete = []
        values = []
        references = {}
        for row in period_rows:
            metric = row["metric"]
            label = CATALOG_EN.get(metric, metric).lower() if english else SUBJECT_FR.get(metric, row["label"])
            if english and metric in {"roa", "roe", "cet1", "nim"}:
                label = label.replace(metric, metric.upper())
            available = [item for item in row["values"] if item["status"] == "available"]
            references.update(dict.fromkeys(ref for item in available for ref in item["references"]))
            leaders = row.get("leaders", [])
            if len(leaders) == 1:
                leads[leaders[0], row["direction"] == -1].append(label)
            elif len(leaders) > 1:
                combined = " / ".join(leaders)
                values.append(f"{combined} are tied on {label}." if english else f"{combined} affichent le même niveau pour {label}.")
            elif len(available) == 1:
                item = available[0]
                display = item["display"]
                if english:
                    values.append(f"{item['bank']}’s {label} was {_english_value(display)}.")
                else:
                    verb = "s’établissent" if label.startswith("les ") else "s’établit"
                    values.append(f"{label} de {item['bank']} {verb} à {display}.")
            elif row.get("comparison_status") != "available":
                incomplete.append(label)
            unavailable = [item["bank"] for item in row["values"] if item["status"] == "unavailable"]
            if unavailable:
                names = ", ".join(unavailable)
                values.append(f"{names}: no verified value for {label}." if english
                              else f"{names} : valeur non identifiée pour {label}.")
                if row.get("comparison_status") and label not in incomplete:
                    incomplete.append(label)
        phrases = []
        for (bank, lower), metrics in leads.items():
            labels = ", ".join(metrics)
            if english:
                phrases.append(f"{bank} had {'the lowest' if lower else 'the highest'} reported or calculated readings for {labels}.")
            else:
                phrases.append(f"{bank} affiche {'les niveaux les plus bas' if lower else 'les niveaux les plus élevés'} sur {labels}.")
        scope = (f"In fiscal {period[2:]}, " if english else f"Sur l’exercice {period[2:]}, ") if period.startswith("FY") else (
            f"In {period}, " if english else f"Au {period.replace('Q', 'T', 1)}, ")
        banks = list(dict.fromkeys(item["bank"] for row in period_rows for item in row["values"]))
        if len(banks) == 2 and phrases:
            scope += (f"comparing {banks[0]} and {banks[1]}, " if english else
                      f"dans la comparaison entre {banks[0]} et {banks[1]}, ")
        sentences = phrases + values
        keys = {row["metric"] for row in period_rows}
        if period == next(reversed(grouped)) and phrases and keys & {"roa", "roe"} and "net_income" in keys:
            sentences.append(
                "Net income measures earnings in dollars. ROA and ROE relate those earnings to assets and equity."
                if english else "Le résultat net mesure le bénéfice en dollars. Le ROA et le ROE le rapportent aux actifs et aux capitaux propres.")
        if period == next(reversed(grouped)) and phrases and "efficiency_ratio" in keys:
            sentences.append(
                "A lower efficiency ratio means a smaller share of revenue went to operating expenses under the same definition."
                if english else "À définition comparable, un coefficient d’exploitation plus bas indique une part plus faible des revenus absorbée par les charges.")
        if incomplete:
            labels = ", ".join(incomplete)
            sentences.append(f"The available evidence does not support a ranking on {labels}." if english
                             else f"Les preuves disponibles ne permettent pas de classer les banques pour {labels}.")
        if sentences:
            paragraphs.append({"text": scope + " ".join(sentences), "references": list(references)})
    return paragraphs


def documentary_narrative(document: dict, english: bool) -> list[dict]:
    excerpts = document["excerpts"]
    if not excerpts:
        return []
    facets = document["facets"]
    bank, year = document["bank"], document["year"]
    period = (f"{'Q' if english else 'T'}{document['quarter']} {year}" if document["quarter"] else str(year))
    descriptions = {
        "exposure": ("l’exposition", "exposure"), "management": ("les dispositifs de gestion", "management measures"),
        "consequence": ("les conséquences possibles", "possible consequences"),
    }
    aspects = [descriptions[key][english] for key in descriptions if key in facets]
    if aspects:
        intro = (f"In its {period} filing, {bank} discusses " if english else f"Dans son dépôt de {period}, {bank} aborde ")
        conjunction = " and " if english else " et "
        intro += conjunction.join([", ".join(aspects[:-1]), aspects[-1]]) + "." if len(aspects) > 1 else aspects[0] + "."
    else:
        intro = (f"{bank} describes the requested topic in its {period} filing." if english else
                 f"Le dépôt de {bank} pour {period} apporte les éléments suivants sur le sujet demandé.")
    if document["factors"]:
        drivers = {
            "noninterest_income": ("des revenus hors intérêts", "in non-interest income"),
            "interest_income": ("du revenu net d’intérêts", "in net interest income"),
            "credit_loss_provision": ("de la provision pour pertes de crédit", "in the credit-loss provision"),
            "noninterest_expense": ("des charges hors intérêts", "in non-interest expense"),
            "income_tax_expense": ("de la charge d’impôt", "in income-tax expense"),
        }
        parts = [("an increase " if factor["direction"] == "increase" else "a decrease ") + drivers[factor["driver"]][1]
                 if english else ("une hausse " if factor["direction"] == "increase" else "une baisse ") + drivers[factor["driver"]][0]
                 for factor in document["factors"]]
        intro += (" The filing attributes the change in net income to factors including " if english else
                  " Le dépôt attribue la variation du résultat net notamment à ") + ", ".join(parts) + "."
    return [{"text": intro, "references": list(dict.fromkeys(item["reference"] for item in excerpts)),
             "quote": excerpts[0]["quote"]}]


def summarize(plan: dict, results: list[dict]) -> dict:
    financial = []
    documents = {}
    for number, result in enumerate(results, 1):
        scope, data = result["arguments"], result["data"]
        if result["tool"] == "analyst":
            financial.extend(_financial(data, f"A{number}"))
        else:
            bank = scope["bank"]
            documents[bank] = documentary_evidence(data, scope, f"R{number}-{bank}", scope["question"])
    for step in plan["steps"]:
        if step["tool"] != "analyst":
            scope = step["arguments"]
            documents.setdefault(scope["bank"], {"bank": scope["bank"], "year": scope["year"],
                  "quarter": scope.get("quarter"), "level": "unavailable", "facets": {}, "factors": [], "excerpts": []})
    common = {}
    if plan["comparison"] and len(documents) == 2:
        first, second = documents.values()
        common = {facet: first["facets"][facet] + second["facets"][facet]
                  for facet in first["facets"] if facet in second["facets"]}
    metrics = plan.get("metrics", []) if plan["intent"] != "documentary" else []
    banks = plan.get("banks", [])
    periods = ([f"Q{q} {y}" for y, q in plan.get("quarters", [])] or
               [f"FY{y}" for y in plan.get("years", [])])
    if banks and metrics and periods:
        indexed = {(r["metric"], r["period"]): r for r in financial}
        financial = []
        for metric in metrics:
            for period in periods:
                row = indexed.get((metric, period), {"metric": metric, "period": period,
                                  "label": METRICS[metric].label if metric in METRICS else metric, "values": []})
                existing = {v["bank"]: v for v in row["values"]}
                row["values"] = [existing.get(bank, {"bank": bank, "status": "unavailable", "value": None})
                                 for bank in banks]
                financial.append(row)
    cells = [v for row in financial for v in row["values"]]
    available = sum(v["status"] == "available" for v in cells)
    local_origin = provenance("deterministic", "completed", generated_at=utc_now())
    return {"coverage": {"expected_cells": len(cells), "available_cells": available, "unavailable_cells": len(cells)-available},
            "financial_provenance": {"fr": local_origin, "en": local_origin}, "financial": financial, "documentary": list(documents.values()), "shared_facets": common,
            "narrative": {lang: _financial_narrative(financial, english) + [
                paragraph for doc in documents.values() for paragraph in documentary_narrative(doc, english)
            ] for lang, english in (("fr", False), ("en", True))},
            "comparison": plan["comparison"], "financial_expected": plan["intent"] != "documentary",
            "method": "deterministic_evidence_assembly"}
