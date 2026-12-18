"""Catalogue : entités, métriques de base (concepts XBRL vérifiés) et métriques dérivées."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

# ticker -> (nom, alias normalisés : minuscules, sans accents)
ENTITIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "JPM": ("JPMorgan Chase", ("jpmorgan chase", "jpmorgan", "jp morgan", "j.p. morgan", "chase")),
    "BAC": ("Bank of America", ("bank of america", "bofa")),
    "WFC": ("Wells Fargo", ("wells fargo",)),
    "C": ("Citigroup", ("citigroup", "citibank", "citi")),
    "GS": ("Goldman Sachs", ("goldman sachs", "goldman")),
    "MS": ("Morgan Stanley", ("morgan stanley",)),
}
ALL_GROUP_WORDS = ("quelle banque", "which bank", "quelle est la meilleure banque", "toutes les banques", "les six banques", "6 banques", "all banks", "six banks",
                   "all six", "banques americaines", "us banks", "american banks", "big six")
YEARS = tuple(range(2020, 2026))
USD = "iso4217:USD"
USD_PER_SHARE = "iso4217:USD/xbrli:shares"


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str                     # flow | instant | ratio_ref (jeu de données DuoMind) | derived
    unit: str                     # USD | USD/share | pct
    concepts: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    note: str = ""
    direction: int | None = None  # 1 = plus haut = mieux ; -1 = plus bas = mieux ; None = neutre

    @property
    def xbrl_unit(self) -> str:
        return USD_PER_SHARE if self.unit == "USD/share" else USD


@dataclass(frozen=True)
class Derived:
    metric: Metric
    formula: str                                   # texte lisible, affiché à l'utilisateur
    inputs: tuple[tuple[str, str], ...]            # (clé de métrique, "same" | "average")
    compute: Callable[[dict[str, Decimal]], Decimal | None]


def _m(**kw) -> Metric:
    return Metric(**kw)


BASE: tuple[Metric, ...] = (
    _m(key="net_interest_income", label="Revenu net d'intérêts (NII)", kind="flow", unit="USD",
       concepts=("us-gaap:InterestIncomeExpenseNet",), direction=1,
       aliases=("net interest income", "nii", "revenu net d'interet", "revenus nets d'interets",
                "produit net d'interet", "marge d'interet nette en dollars"),
       note="Valeur publiée (reported), non ajustée sur base FTE/managed."),
    _m(key="noninterest_income", label="Revenus hors intérêts", kind="flow", unit="USD",
       concepts=("us-gaap:NoninterestIncome",), direction=1,
       aliases=("noninterest income", "non-interest income", "non interest income",
                "revenus hors interets", "produits hors interets")),
    _m(key="total_revenue", label="Revenus nets totaux", kind="flow", unit="USD",
       concepts=("us-gaap:Revenues", "us-gaap:RevenuesNetOfInterestExpense"), direction=1,
       aliases=("total revenue", "total revenues", "net revenue", "net revenues", "revenue", "revenues",
                "revenus", "chiffre d'affaires", "produit net bancaire", "pnb"),
       note="Revenus nets des charges d'intérêts ; le concept XBRL utilisé diffère selon la banque."),
    _m(key="noninterest_expense", label="Charges hors intérêts", kind="flow", unit="USD",
       concepts=("us-gaap:NoninterestExpense",), direction=-1,
       aliases=("noninterest expense", "non-interest expense", "non interest expense", "operating expenses",
                "charges hors interets", "charges d'exploitation", "frais generaux", "couts")),
    _m(key="pretax_income", label="Résultat avant impôt", kind="flow", unit="USD",
       concepts=("us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",),
       direction=1, aliases=("pretax income", "income before tax", "income before income tax",
                             "resultat avant impot", "benefice avant impot")),
    _m(key="net_income", label="Résultat net (part du groupe)", kind="flow", unit="USD",
       concepts=("us-gaap:NetIncomeLoss",), direction=1,
       aliases=("net income", "resultat net", "benefice net", "profit", "profits", "benefice", "earnings",
                "net profit")),
    _m(key="net_income_common", label="Résultat net revenant aux actions ordinaires", kind="flow", unit="USD",
       concepts=("us-gaap:NetIncomeLossAvailableToCommonStockholdersBasic",), direction=1,
       aliases=("net income to common", "net income available to common", "resultat net actions ordinaires")),
    _m(key="eps_diluted", label="Bénéfice par action dilué", kind="flow", unit="USD/share",
       concepts=("us-gaap:EarningsPerShareDiluted",), direction=1,
       aliases=("diluted eps", "eps", "earnings per share", "benefice par action", "bpa")),
    _m(key="provision", label="Provision pour pertes de crédit", kind="flow", unit="USD",
       concepts=("us-gaap:ProvisionForLoanLeaseAndOtherLosses",), direction=-1,
       aliases=("provision for credit losses", "credit loss provision", "provision", "provisions",
                "cout du risque"),
       note="Une valeur négative correspond à une reprise nette. Disponible seulement pour les banques qui balisent cette ligne avec le concept standard ; sinon non calculée."),
    _m(key="total_assets", label="Total des actifs", kind="instant", unit="USD",
       concepts=("us-gaap:Assets",), direction=None,
       aliases=("total assets", "assets", "total des actifs", "actifs", "taille du bilan", "bilan")),
    _m(key="total_liabilities", label="Total des passifs", kind="instant", unit="USD",
       concepts=("us-gaap:Liabilities",), direction=None,
       aliases=("total liabilities", "liabilities", "total des passifs", "passifs")),
    _m(key="shareholders_equity", label="Capitaux propres (part du groupe)", kind="instant", unit="USD",
       concepts=("us-gaap:StockholdersEquity",), direction=1,
       aliases=("shareholders' equity", "stockholders' equity", "shareholders equity", "equity",
                "capitaux propres", "fonds propres comptables")),
    _m(key="deposits", label="Dépôts", kind="instant", unit="USD",
       concepts=("us-gaap:Deposits",), direction=1, aliases=("deposits", "depots")),
    # Ratios publiés : lus (sans modification) dans le jeu de données DuoMind déjà contrôlé.
    _m(key="nim", label="Marge nette d'intérêt (NIM, publiée)", kind="ratio_ref", unit="pct", direction=1,
       aliases=("net interest margin", "net interest yield", "nim", "marge nette d'interet",
                "marge d'interet nette"),
       note="Définition propre à chaque banque (base FTE ou non) : comparer avec prudence."),
    _m(key="cet1", label="Ratio CET1 (publié)", kind="ratio_ref", unit="pct", direction=1,
       aliases=("common equity tier 1", "cet1", "cet 1", "ratio cet1", "fonds propres de base"),
       note="Approche réglementaire propre à chaque banque (standardisée ou avancée)."),
)


def _pct(num: str, den: str):
    def compute(v: dict[str, Decimal]):
        if v.get(den) in (None, Decimal(0)) or v.get(num) is None:
            return None
        return v[num] / v[den] * 100
    return compute


def _ret(num: str, den: str):
    def compute(v: dict[str, Decimal]):
        if v.get(num) is None or v.get(den) in (None, Decimal(0)):
            return None
        return v[num] / v[den] * 100
    return compute


DERIVED: tuple[Derived, ...] = (
    Derived(_m(key="efficiency_ratio", label="Coefficient d'exploitation", kind="derived", unit="pct",
               direction=-1, aliases=("efficiency ratio", "cost to income", "cost-income", "overhead ratio",
                                      "coefficient d'exploitation", "ratio d'efficience", "efficience", "efficacite",
                                      "efficiency", "efficace")),
            "charges hors intérêts ÷ revenus nets totaux × 100",
            (("noninterest_expense", "same"), ("total_revenue", "same")),
            _pct("noninterest_expense", "total_revenue")),
    Derived(_m(key="nii_share", label="Part du NII dans les revenus", kind="derived", unit="pct",
               direction=None, aliases=("nii share", "part du nii", "dependance au nii")),
            "revenu net d'intérêts ÷ revenus nets totaux × 100",
            (("net_interest_income", "same"), ("total_revenue", "same")),
            _pct("net_interest_income", "total_revenue")),
    Derived(_m(key="equity_to_assets", label="Capitaux propres / total des actifs", kind="derived", unit="pct",
               direction=1, aliases=("equity to assets", "equity ratio", "capitaux propres sur actifs",
                                     "levier comptable")),
            "capitaux propres ÷ total des actifs × 100",
            (("shareholders_equity", "same"), ("total_assets", "same")),
            _pct("shareholders_equity", "total_assets")),
    Derived(_m(key="roa", label="ROA (résultat net / actifs moyens)", kind="derived", unit="pct",
               direction=1, aliases=("roa", "return on assets", "rendement des actifs"),
               note="Calcul DuoMind simplifié (moyenne début/fin d'exercice) ; non publié par la banque."),
            "résultat net ÷ moyenne(actifs début, actifs fin) × 100",
            (("net_income", "same"), ("total_assets", "average")),
            _ret("net_income", "total_assets")),
    Derived(_m(key="roe", label="ROE (résultat net / capitaux propres moyens)", kind="derived", unit="pct",
               direction=1, aliases=("roe", "return on equity", "rendement des capitaux propres"),
               note="Calcul DuoMind simplifié ; différent du ROE/ROTCE publié par chaque banque."),
            "résultat net ÷ moyenne(capitaux propres début, fin) × 100",
            (("net_income", "same"), ("shareholders_equity", "average")),
            _ret("net_income", "shareholders_equity")),
)

METRICS: dict[str, Metric] = {m.key: m for m in BASE} | {d.metric.key: d.metric for d in DERIVED}
DERIVED_BY_KEY: dict[str, Derived] = {d.metric.key: d for d in DERIVED}
PROFITABILITY = ("net_income", "roe", "roa", "efficiency_ratio")
OVERVIEW = ("total_revenue", "net_income", "eps_diluted", "efficiency_ratio", "roe", "total_assets")
