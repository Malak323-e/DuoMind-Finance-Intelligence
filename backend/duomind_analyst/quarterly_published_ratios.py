"""Conservatively read a document-specific published ratio, without comparison."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from lxml import html

from quarterly_documents import cached_records, local_path, validate_document

PILOT_HASH = "ba49a4984086a6756d9924694036230baa048dbcfe1913a25550f9f9635b77f1"


def published_ratios(bank: str, year: int, quarter: int) -> list[dict]:
    """Return only the explicitly reviewed JPM Q2 2025 table; no derived values."""
    if (bank, year, quarter) != ("JPM", 2025, 2):
        return []
    try:
        record = cached_records(bank).get((year, quarter))
        if not record or record["accession"] != "0000019617-25-000615":
            return []
        path = local_path(record)
        if validate_document(path, record) != PILOT_HASH:
            return []
        root = html.parse(str(path))
        matches = []
        for row in root.xpath("//tr"):
            cells = [" ".join(cell.text_content().split()) for cell in row.xpath("./td|./th")]
            cells = [cell for cell in cells if cell]
            if len(cells) < 2 or cells[0] != "Return on assets(b)":
                continue
            tables = row.xpath("ancestor::table[1]")
            if not tables:
                continue
            header = " ".join(" ".join(r.text_content().split()) for r in tables[0].xpath(".//tr")[:4])
            if "2Q251Q254Q243Q242Q24" not in header.replace(" ", ""):
                continue
            if not re.fullmatch(r"\d+(?:\.\d+)?", cells[1]):
                continue
            matches.append((Decimal(cells[1]), header, " ".join(row.text_content().split())))
        if len(matches) != 1:
            return []
        text = " ".join(root.getroot().text_content().split())
        # Note (b) must occur near the selected row, not merely elsewhere in the report.
        row_offset = text.find(matches[0][2])
        if row_offset < 0 or not re.search(r"\(b\)\s*Ratios are based upon annualized amounts\.", text[row_offset:row_offset + 12000], re.I):
            return []
        return [{"metric": "roa", "label": "Return on assets", "value": str(matches[0][0]), "unit": "%",
                 "period": "Q2 2025", "method": "published", "quality_status": "documented_review_required",
                 "definition": "Ratio publié sous le libellé Return on assets ; dénominateur exact à vérifier.",
                 "annualization": "La note (b) indique que les ratios reposent sur des montants annualisés.",
                 "comparison_allowed": False,
                 "warning": "Valeur individuelle publiée, non certifiée ; comparaison bloquée tant que les méthodologies ne sont pas établies.",
                 "source": {"form": "10-Q", "accession_number": record["accession"], "official_url": record["url"],
                            "sha256": PILOT_HASH, "row": matches[0][2], "header": matches[0][1]}}]
    except (OSError, ValueError, InvalidOperation, TypeError, KeyError):
        return []
