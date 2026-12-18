from __future__ import annotations

import csv
import io
import re
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Record
from .report_data import RATIO_UNITS, ReportData, display_unit, metric_label, period_key


def safe_text(value: str) -> str:
    clean = ILLEGAL_CHARACTERS_RE.sub("", value)
    stripped = re.sub(r"^[\s\ufeff\u200b]+", "", clean)
    if clean.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + clean
    return clean


def _headers(english: bool) -> tuple[str, ...]:
    return (("Bank", "Period", "Metric key", "Metric", "Value", "Unit", "Quality status",
             "Period start", "Period end", "SEC sources", "Warnings") if english else
            ("Banque", "Période", "Code indicateur", "Indicateur", "Valeur", "Unité", "Statut qualité",
             "Début de période", "Fin de période", "Sources SEC", "Avertissements"))


def _row(record: Record, english: bool) -> tuple:
    start, end = record.context[1:] if len(record.context) == 3 else (None, None)
    return (record.bank, record.period, record.metric, metric_label(record.metric, english), record.value,
            display_unit(record.unit), record.status, start, end,
            " | ".join(source.url for source in record.sources if source.url),
            " | ".join(record.warnings))


def export_csv(data: ReportData) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter="," if data.english else ";")
    writer.writerow(_headers(data.english))
    for record in data.primary.collection.records:
        row = []
        for value in _row(record, data.english):
            if isinstance(value, Decimal):
                value = format(value, "f")
                row.append(value if data.english else value.replace(".", ","))
            else:
                row.append(safe_text(value) if isinstance(value, str) else value)
        writer.writerow(row)
    return stream.getvalue().encode("utf-8-sig")


def _sheet(book: Workbook, title: str, headers: tuple[str, ...], rows) -> None:
    page = book.create_sheet(title)
    page.sheet_view.showGridLines = False
    page.freeze_panes = "A2"
    page.append(headers)
    for values in rows:
        page.append([safe_text(value) if isinstance(value, str) else value for value in values])
    page.auto_filter.ref = page.dimensions
    for cell in page[1]:
        cell.fill = PatternFill("solid", fgColor="101A2C")
        cell.font = Font(color="BCF4FA", bold=True)
    for cells in page.iter_cols():
        widest = max(len(str(cell.value or "")) for cell in cells)
        page.column_dimensions[get_column_letter(cells[0].column)].width = min(62, max(14, widest + 2))
        for cell in cells[1:]:
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F1F7FA")
            if cell.data_type == "n" and cell.value is not None:
                cell.number_format = "#,##0.##########"
            if isinstance(cell.value, str):
                cell.data_type = "s"
                cell.alignment = Alignment(vertical="top", wrap_text=True)


def export_excel(data: ReportData) -> bytes:
    en = data.english
    records = data.primary.collection.records
    book = Workbook()
    book.remove(book.active)
    quality = data.primary.quality
    _sheet(book, "Summary" if en else "Synthèse", ("Field" if en else "Champ", "Value" if en else "Valeur"), [
        ("Report" if en else "Rapport", "DuoMind Finance Intelligence"),
        ("Banks" if en else "Banques", data.bank_title), ("Period" if en else "Période", data.period_title),
        ("Scope" if en else "Périmètre", data.scope.view), ("Generated" if en else "Généré", data.generated_at.isoformat()),
        ("Available values" if en else "Valeurs disponibles", quality["available"]),
        ("Missing values" if en else "Valeurs manquantes", quality["missing"]),
    ])
    headers = _headers(en)
    _sheet(book, "Financial Data" if en else "Données financières", headers, (_row(r, en) for r in records))
    for quarterly, title in [(False, ("Historique annuel", "Annual History")), (True, ("Historique trimestriel", "Quarterly History"))]:
        selected = [r for r in records if bool(period_key(r.period)[1]) == quarterly]
        if len({r.period for r in selected}) > 1:
            _sheet(book, title[en], headers, (_row(r, en) for r in selected))
    ratios = [record for record in records if record.unit in RATIO_UNITS]
    if ratios:
        _sheet(book, "Financial Ratios" if en else "Ratios financiers", headers, (_row(r, en) for r in ratios))
    _sheet(book, "SEC Sources" if en else "Sources SEC",
           ("Bank", "Period", "Metric key", "Accession", "URL") if en else ("Banque", "Période", "Indicateur", "Dépôt", "URL"),
           ((r.bank, r.period, r.metric, source.accession, source.url) for r in records for source in r.sources))
    notes = [("Trace", entry["agent"], entry["status"]) for entry in data.traces]
    notes += [("Quality" if en else "Qualité", item["bank"], item["status"]) for item in quality["reconciliation"]]
    notes += [("Limit" if en else "Limite", "", limit) for limit in data.primary.limits]
    notes += [("Coverage" if en else "Couverture", f"{r.bank} {r.period} {r.metric}", r.status) for r in records]
    _sheet(book, "Quality and Traceability" if en else "Qualité et traçabilité",
           ("Type", "Scope", "Detail") if en else ("Type", "Périmètre", "Détail"), notes)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()
