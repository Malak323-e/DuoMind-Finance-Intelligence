from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import zip_longest

from duomind_analyst.catalog import METRICS
from quarterly import QUARTERLY_METRICS

from .models import Collection, FactRecord, Insight, Record, Source

CATALOG_EN = {
    "total_assets": "Total assets", "total_liabilities": "Total liabilities", "net_income": "Net income",
    "net_interest_income": "Net interest income", "total_revenue": "Total net revenue",
    "noninterest_income": "Non-interest income", "noninterest_expense": "Non-interest expense",
    "pretax_income": "Pre-tax income", "net_income_common": "Net income attributable to common shares",
    "eps_diluted": "Diluted earnings per share", "provision": "Provision for credit losses",
    "shareholders_equity": "Shareholders’ equity", "deposits": "Deposits",
    "nim": "Net interest margin (NIM)", "cet1": "CET1 ratio", "roa": "Return on assets (ROA)",
    "roe": "Return on equity (ROE)", "efficiency_ratio": "Efficiency ratio",
    "nii_share": "Net interest income share", "equity_to_assets": "Equity-to-assets ratio",
    "net_loans": "Net loans", "interest_income": "Interest income", "interest_expense": "Interest expense",
    "revenue_net_of_interest": "Revenue net of interest expense",
}
CATALOG_FR = {**QUARTERLY_METRICS, **{key: metric.label for key, metric in METRICS.items()},
              "net_loans": "Prêts nets", "interest_income": "Produits d’intérêts", "interest_expense": "Charges d’intérêts",
              "revenue_net_of_interest": "Revenus nets des charges d’intérêts"}
READINGS = {
    "balance_scale": ("Cet indicateur renseigne sur la taille et la structure du bilan.",
                      "This measure puts the size and structure of the balance sheet in context."),
    "profitability": ("Cet indicateur situe la rentabilité comptable sur le périmètre présenté.",
                      "This measure puts accounting profitability in context for the reported scope."),
    "return_assets": ("Le rendement des actifs rapporte le résultat à la base d’actifs et tient compte de la taille du bilan.",
                      "Return on assets relates earnings to the asset base and accounts for balance-sheet size."),
    "return_equity": ("Le rendement des capitaux propres rapporte le résultat aux capitaux investis.",
                      "Return on equity relates earnings to the equity capital base."),
    "interest": ("Cet indicateur isole la composante liée aux intérêts.", "This measure isolates the interest component."),
    "capital": ("Ce ratio situe le niveau de fonds propres réglementaires selon la méthode du dépôt.",
                "This ratio puts regulatory capital in context under the filing’s methodology."),
    "costs": ("Cet indicateur renseigne sur les charges ou l’efficience selon sa définition.",
              "This measure provides context on expenses or efficiency under its definition."),
    "credit": ("Cette mesure éclaire le montant comptabilisé au titre du risque de crédit.",
               "This measure sheds light on the amount recognized for credit risk."),
    "revenue": ("Cette mesure donne un repère sur la composition ou le niveau des revenus.",
                "This measure provides context on the composition or level of revenue."),
}
METRIC_READINGS = {
    "balance_scale": {"total_assets", "total_liabilities", "shareholders_equity", "deposits", "net_loans", "equity_to_assets"},
    "profitability": {"net_income", "pretax_income", "net_income_common", "eps_diluted"},
    "return_assets": {"roa"}, "return_equity": {"roe"},
    "interest": {"net_interest_income", "interest_income", "interest_expense", "nii_share", "nim"},
    "capital": {"cet1"}, "costs": {"noninterest_expense", "efficiency_ratio"}, "credit": {"provision"},
    "revenue": {"noninterest_income", "total_revenue", "revenue_net_of_interest"},
}
MAX_FACTS = 42
MAX_INSIGHTS = 6
BRIEFING_METRICS = ("net_income", "total_assets", "total_liabilities", "roe", "roa", "efficiency_ratio",
                    "total_revenue", "revenue_net_of_interest", "net_interest_income", "provision")

SUBJECT_FR = {
    "total_assets": "le total des actifs", "total_liabilities": "le total des passifs",
    "net_income": "le résultat net", "net_interest_income": "le revenu net d’intérêts",
    "interest_income": "les produits d’intérêts", "interest_expense": "les charges d’intérêts",
    "total_revenue": "les revenus nets totaux", "revenue_net_of_interest": "les revenus nets des charges d’intérêts",
    "noninterest_income": "les revenus hors intérêts", "noninterest_expense": "les charges hors intérêts",
    "pretax_income": "le résultat avant impôt", "net_income_common": "le résultat des actionnaires ordinaires",
    "eps_diluted": "le bénéfice dilué par action", "provision": "la provision pour pertes de crédit",
    "shareholders_equity": "les capitaux propres", "deposits": "les dépôts", "net_loans": "les prêts nets",
    "nim": "la marge nette d’intérêt", "cet1": "le ratio CET1", "roa": "le ROA", "roe": "le ROE",
    "efficiency_ratio": "le coefficient d’exploitation", "nii_share": "la part du NII dans les revenus",
    "equity_to_assets": "le ratio capitaux propres sur actifs",
}


def _period(period: str, english: bool) -> str:
    if english:
        return f"fiscal {period[2:]}" if period.startswith("FY") else period
    if period.startswith("FY"):
        return f"l’exercice {period[2:]}"
    if period.startswith("Q"):
        quarter = ("premier", "deuxième", "troisième", "quatrième")[int(period[1]) - 1]
        return f"{quarter} trimestre {period[3:]}"
    return period


def _display(value: Decimal, unit: str, english: bool) -> str:
    scale, label = {
        "USD": (Decimal("1e9"), "bn USD" if english else "Md USD"),
        "USD/share": (1, "USD/share" if english else "USD/action"),
        "pct": (1, "%"), "relative_pct": (1, "%"), "pp": (1, "pp" if english else "points de pourcentage"),
    }[unit]
    scaled = value / scale
    precision = Decimal("0.01") if unit in {"pp", "pct", "relative_pct", "USD/share"} or abs(scaled) >= 1 else Decimal("0.001")
    number = scaled.quantize(precision, rounding=ROUND_HALF_UP)
    if not english and unit == "pp" and abs(number) < 2:
        label = "point de pourcentage"
    if not number and value:
        threshold = str(precision) if english else str(precision).replace(".", ",")
        return f"<{threshold} {label}" if value > 0 else f"entre −{threshold} et 0 {label}" if not english else f"between −{threshold} and 0 {label}"
    text = f"{number:,f}".rstrip("0").rstrip(".").replace("-", "−")
    if not english:
        text = text.replace(",", "\u202f").replace(".", ",")
    return f"{text} {label}"


@dataclass(frozen=True)
class FinancialFact:
    id: str
    kind: str
    first: Record
    second: Record | None
    amount: Decimal
    unit: str
    review_required: bool

    @property
    def metric(self) -> str:
        return self.first.metric

    @property
    def sources(self) -> tuple[Source, ...]:
        return tuple(dict.fromkeys(self.first.sources + (self.second.sources if self.second else ())))

    @property
    def readings(self) -> tuple[str, ...]:
        return tuple(key for key, metrics in METRIC_READINGS.items() if self.metric in metrics)

    def input_records(self) -> list[FactRecord]:
        related = (self.first, self.second) if self.second else (self.first,)
        return [FactRecord(bank=r.bank, period=r.period, value=str(r.value), unit=r.unit, quality=r.status,
                           sources=list(r.sources)) for r in related]

    def clause(self, english: bool) -> tuple[str, str]:
        a, b = self.first, self.second
        statement = self.render(english, include_review_note=False).text.split(". ", 1)[0].rstrip(".")
        if b and self.kind != "gap":
            start, finish = _period(a.period, english), _period(b.period, english)
            if not english and not a.period.startswith("FY"):
                start, finish = "le " + start, "le " + finish
            period = f"from {start} to {finish}" if english else f"entre {start} et {finish}"
        else:
            label = _period(a.period, english)
            period = f"in {label}" if english else f"au titre de {label}" if a.period.startswith("FY") else f"au {label}"
        predicate = statement.split(", ", 1)[1]
        bank_names = {a.bank, b.bank} if b else {a.bank}
        if not english and predicate.split(maxsplit=1)[0] not in bank_names:
            predicate = predicate[0].lower() + predicate[1:]
        return predicate, period

    def render(self, english: bool, emphasis: str = "plain", reading: str | None = None,
               *, variant: int = 0, include_review_note: bool = True) -> Insight:
        a, b = self.first, self.second
        label = CATALOG_EN[self.metric]
        subject = label if self.metric in {"roa", "roe", "cet1", "nim"} else label.lower()
        if not english:
            subject = SUBJECT_FR[self.metric]
        if self.metric == "roa" and a.status == "documented_review_required":
            subject = "published return on assets" if english else "le rendement des actifs publié"
        amount = _display(abs(self.amount) if b else self.amount, self.unit, english)
        period = _period(a.period, english)
        as_of = f"In {period}" if english else f"Sur {period}" if a.period.startswith("FY") else f"Au {period}"
        if b is None:
            plural = not english and subject.startswith("les ")
            english_verb = "were" if self.metric in {"total_assets", "total_liabilities", "deposits", "net_loans",
                                                     "noninterest_expense", "interest_expense"} else "was"
            text = (f"{as_of}, {a.bank}’s {subject} {english_verb} {amount}." if english else
                    f"{as_of}, {subject} de {a.bank} {'s’établissent' if plural else 's’établit'} à {amount}.")
        elif self.kind == "gap":
            high, low = (b.bank, a.bank) if self.amount >= 0 else (a.bank, b.bank)
            if self.amount == 0:
                text = (f"{as_of}, {high} and {low} had the same figure for {subject}." if english else
                        f"{as_of}, {high} et {low} affichent le même niveau pour {subject}.")
            elif variant % 2:
                text = (f"{as_of}, {high} reported a higher figure than {low} for {subject}, with a gap of {amount}." if english else
                        f"{as_of}, {high} affiche un niveau supérieur à celui de {low} pour {subject}. L’écart est de {amount}.")
            else:
                text = (f"{as_of}, the figure for {subject} was {amount} higher at {high} than at {low}." if english else
                        f"{as_of}, {high} dépasse {low} de {amount} sur {subject}.")
        else:
            finish = _period(b.period, english)
            if english:
                verb = "held steady" if not self.amount else f"{'rose' if self.amount > 0 else 'fell'} by {amount}"
                text = f"From {period} to {finish}, {a.bank}’s {subject} {verb}."
            else:
                if not a.period.startswith("FY"):
                    period, finish = f"le {period}", f"le {finish}"
                plural = subject.startswith("les ")
                verb = ("restent au même niveau" if plural else "reste au même niveau") if not self.amount else (
                    f"{('progressent' if plural else 'progresse') if self.amount > 0 else ('reculent' if plural else 'recule')} de {amount}"
                )
                text = f"Entre {period} et {finish}, {subject} de {a.bank} {verb}."
        if (b and a.value is not None and b.value is not None and a.bank == b.bank
                and self.metric in {"net_income", "pretax_income", "net_income_common"}):
            if a.value < 0 < b.value:
                text += " It moved from a loss to a profit." if english else " La banque passe d’une perte à un bénéfice."
            elif b.value < 0 < a.value:
                text += " It moved from a profit to a loss." if english else " La banque passe d’un bénéfice à une perte."
        if self.metric == "efficiency_ratio" and not english:
            text = text.replace("progresse de", "augmente de").replace("recule de", "diminue de")
        if reading:
            text += " " + READINGS[reading][english]
        if self.review_required and include_review_note:
            text += (" Check for differing filing versions before interpreting this change." if english
                     else " Vérifier les versions des dépôts avant d’interpréter cette variation.")
        if emphasis == "context" and self.kind == "level":
            text = ("For context, " if english else "Pour situer le niveau, ") + text[0].lower() + text[1:]
        return Insight(fact_id=self.id, text=text, kind=self.kind,
                       metric=self.metric, amount=str(self.amount), unit=self.unit, records=self.input_records(),
                       sources=list(self.sources), review_required=self.review_required)


class FinancialAnalysisAgent:
    def prepare(self, data: Collection, *, limit: int | None = MAX_FACTS) -> dict[str, FinancialFact]:
        # Interleave bank/indicator groups to preserve representation when the prompt is capped.
        grouped = defaultdict(list)
        for row in reversed(data.comparisons):
            if row.first.sources and row.second.sources:
                grouped[row.first.metric, row.first.bank].append(
                    (row.kind, row.first, row.second, row.difference, row.unit, row.review_required))
        for record in reversed(data.records):
            if record.value is not None:
                grouped[record.metric, record.bank].append(
                    ("level", record, None, record.value, record.unit, False))
        # Put recent comparable gaps and historical changes within the bounded model context.
        for bucket in grouped.values():
            bucket.sort(key=lambda row: (row[0] == "level", row[0] != "gap"))
        by_metric = defaultdict(list)
        for (metric, _), bucket in grouped.items():
            by_metric[metric].append(bucket)
        metrics = sorted(by_metric, key=lambda metric: BRIEFING_METRICS.index(metric)
                         if metric in BRIEFING_METRICS else len(BRIEFING_METRICS))
        balanced = [(
            row for column in zip_longest(*by_metric[metric]) for row in column if row is not None
        ) for metric in metrics]
        rows = (row for column in zip_longest(*balanced) for row in column if row is not None)
        if limit and len({r.period for r in data.records}) > 1:
            pool = list(rows)
            # Reserve slots for metrics and chronological endpoints before spending the rest on recent gaps.
            anchors = {}
            for item in pool:
                anchors.setdefault(("metric", item[1].metric), item)
            timeline = sorted(pool, key=lambda v: (v[1].period[-4:], v[1].period))
            for item in timeline:
                anchors.setdefault(("period", item[1].period, item[1].bank), item)
            for item in timeline:
                if item[0] in {"trend", "qoq", "yoy"}:
                    anchors.setdefault(("first_change", item[1].metric, item[1].bank), item)
            ordered = list(dict.fromkeys([*anchors.values(), *pool]))
            rows = iter(ordered)
        facts = {}
        for index, row in enumerate(rows, start=1):
            if limit is not None and index > limit:
                break
            key = f"F{index}"
            facts[key] = FinancialFact(key, *row)
        return facts

    @staticmethod
    def fallback(facts: dict[str, FinancialFact], english: bool) -> list[Insight]:
        reviews: set[str] = set()
        output = []
        for index, fact in enumerate(list(facts.values())[:MAX_INSIGHTS]):
            output.append(fact.render(english, variant=index, include_review_note=fact.metric not in reviews))
            if fact.review_required:
                reviews.add(fact.metric)
        return output

    def chart_defaults(self, data: Collection, english: bool) -> dict[str, list[Insight]]:
        records = defaultdict(list)
        comparisons = defaultdict(list)
        for row in data.records:
            records[row.metric].append(row)
        for pair in data.comparisons:
            comparisons[pair.first.metric].append(pair)
        output = {}
        for metric, rows in records.items():
            group = Collection(records=rows, comparisons=comparisons[metric])
            choices = list(self.prepare(group).values())
            if choices:
                gap = next((fact for fact in choices if fact.kind == "gap"), None)
                changes = [fact for fact in choices if fact.kind in {"trend", "qoq", "yoy"}]
                by_bank = {}
                for fact in changes:
                    by_bank.setdefault((fact.first.bank, fact.unit), []).append(fact)
                highlights = [max(items, key=lambda f: abs(f.amount)) for items in by_bank.values()]
                chosen = list(dict.fromkeys(f for f in (gap, *highlights) if f)) or choices[:2]
                output[metric] = [fact.render(english, variant=index,
                    reading=fact.readings[0] if index == 0 and fact.readings else None).model_copy(
                    update={"fact_id": f"{metric}-{fact.id}"}) for index, fact in enumerate(chosen)]
        return output
