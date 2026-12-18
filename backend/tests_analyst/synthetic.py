"""Rapports iXBRL SYNTHÉTIQUES pour les tests (« TEST ONLY » : aucun chiffre officiel)."""
from __future__ import annotations

from pathlib import Path

HEAD = """<?xml version='1.0' encoding='ASCII'?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12" xmlns:xbrli="http://www.xbrl.org/2003/instance"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
 xmlns:dei="http://xbrl.sec.gov/dei/2025" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><body><ix:header><ix:resources>
{contexts}
<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
<xbrli:unit id="usdps"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator>
<xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
</ix:resources></ix:header>
{dei}
{facts}
</body></html>"""


def _ctx(cid, start, end, dim=None):
    period = (f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
              if start else f"<xbrli:instant>{end}</xbrli:instant>")
    seg = (f'<xbrli:segment><xbrldi:explicitMember dimension="{dim[0]}">{dim[1]}</xbrldi:explicitMember></xbrli:segment>'
           if dim else "")
    return (f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000001'
            f"</xbrli:identifier>{seg}</xbrli:entity><xbrli:period>{period}</xbrli:period></xbrli:context>")


def fact(concept, ctx, value, unit="usd", scale=6, decimals="-6", sign=None, fmt="ixt:num-dot-decimal", fid=None):
    attrs = (f'name="{concept}" contextRef="{ctx}" unitRef="{unit}" decimals="{decimals}" scale="{scale}" format="{fmt}"'
             + (f' sign="{sign}"' if sign else "") + (f' id="{fid}"' if fid else ""))
    return f"<ix:nonFraction {attrs}>{value}</ix:nonFraction>"


def make_report(path: Path, ticker: str, fy: int, values: dict, *, with_prior: bool = True,
                extra_facts: str = "", fy_focus: str | None = None) -> Path:
    """values : concept -> (valeur FY en M$, valeur FY-1 en M$) ; bilan : instants ; flux : annuels."""
    flows = {"us-gaap:InterestIncomeExpenseNet", "us-gaap:NoninterestExpense", "us-gaap:NoninterestIncome",
             "us-gaap:Revenues", "us-gaap:RevenuesNetOfInterestExpense", "us-gaap:NetIncomeLoss",
             "us-gaap:IncomeTaxExpenseBenefit"}
    contexts = [_ctx("d0", f"{fy}-01-01", f"{fy}-12-31"), _ctx("d1", f"{fy - 1}-01-01", f"{fy - 1}-12-31"),
                _ctx("i0", None, f"{fy}-12-31"), _ctx("i1", None, f"{fy - 1}-12-31"),
                _ctx("seg", f"{fy}-01-01", f"{fy}-12-31", ("us-gaap:StatementBusinessSegmentsAxis", "x:CardMember"))]
    facts = []
    for n, (concept, (cur, prior)) in enumerate(values.items()):
        c0, c1 = ("d0", "d1") if concept in flows else ("i0", "i1")
        facts.append(fact(concept, c0, f"{cur:,}", fid=f"f{n}a"))
        if with_prior and prior is not None:
            facts.append(fact(concept, c1, f"{prior:,}", fid=f"f{n}b"))
    # même concept au niveau d'un segment : ne doit JAMAIS être pris pour le consolidé
    facts.append(fact("us-gaap:Revenues", "seg", "1", fid="fseg"))
    dei = (f'<ix:nonNumeric name="dei:DocumentType" contextRef="d0">10-K</ix:nonNumeric>'
           f'<ix:nonNumeric name="dei:DocumentPeriodEndDate" contextRef="d0">December 31, {fy}</ix:nonNumeric>'
           f'<ix:nonNumeric name="dei:DocumentFiscalYearFocus" contextRef="d0">{fy_focus or fy}</ix:nonNumeric>'
           f'<ix:nonNumeric name="dei:EntityRegistrantName" contextRef="d0">TEST ONLY {ticker}</ix:nonNumeric>')
    path.write_text(HEAD.format(contexts="\n".join(contexts), dei=dei, facts="\n".join(facts) + extra_facts),
                    encoding="utf-8")
    return path


BANK_A = {  # M$ : (exercice, exercice précédent) — valeurs fictives
    "us-gaap:Revenues": (1000, 900), "us-gaap:NoninterestExpense": (600, 585), "us-gaap:NetIncomeLoss": (200, 150),
    "us-gaap:InterestIncomeExpenseNet": (500, 450), "us-gaap:Assets": (10000, 9000),
    "us-gaap:Liabilities": (9200, 8300), "us-gaap:StockholdersEquity": (800, 700), "us-gaap:Deposits": (6000, 5500)}
BANK_B = {
    "us-gaap:RevenuesNetOfInterestExpense": (800, 780), "us-gaap:NoninterestExpense": (400, 390),
    "us-gaap:NetIncomeLoss": (240, 220), "us-gaap:InterestIncomeExpenseNet": (300, 310),
    "us-gaap:Assets": (5000, 4800), "us-gaap:Liabilities": (3000, 2900), "us-gaap:StockholdersEquity": (2000, 1900),
    "us-gaap:Deposits": (3000, 2900)}


def make_backend(root: Path) -> Path:
    """Backend factice : JPM (BANK_A) et BAC (BANK_B) sur FY2024 et FY2025."""
    folder = root / ".cache" / "sec_filings_catalogue"
    folder.mkdir(parents=True)
    for ticker, base in (("JPM", BANK_A), ("BAC", BANK_B)):
        make_report(folder / f"{ticker}_2025_000000000000000001.html", ticker, 2025, base)
        shifted = {k: (v[1], None) for k, v in base.items()}
        make_report(folder / f"{ticker}_2024_000000000000000002.html", ticker, 2024, shifted, with_prior=False)
    return root
