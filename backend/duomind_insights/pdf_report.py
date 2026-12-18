from __future__ import annotations
from itertools import combinations

from collections import defaultdict
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from html import escape
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, KeepTogether, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .analysis import FinancialAnalysisAgent
from .models import Collection, InsightsResult, Record, Source
from .report_data import RATIO_UNITS, ReportData, display_unit, metric_label, number, period_key, period_label

NAVY = colors.HexColor("#101A2C")
INK = colors.HexColor("#182D44")
MUTED = colors.HexColor("#486075")
CYAN = colors.HexColor("#22D3EE")
TEAL = colors.HexColor("#08778D")
PAPER = colors.HexColor("#F0F6F9")
LINE = colors.HexColor("#CFDEE8")
BANK_ORDER = ("JPM", "BAC", "WFC", "C", "GS", "MS")
PALETTE = [colors.HexColor(c) for c in ("#08778D", "#7251B6", "#A64713", "#14694C", "#4857A4", "#A12B62")]
FONT_DIR = Path(reportlab.__file__).with_name("fonts")
pdfmetrics.registerFont(TTFont("DuoMind", str(FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("DuoMindBold", str(FONT_DIR / "VeraBd.ttf")))
pdfmetrics.registerFontFamily("DuoMind", normal="DuoMind", bold="DuoMindBold")

STYLES = {
    "cover_brand": ParagraphStyle("cover_brand", fontName="DuoMindBold", textColor=CYAN, fontSize=15, leading=20, spaceAfter=18),
    "cover_title": ParagraphStyle("cover_title", fontName="DuoMindBold", textColor=colors.white, fontSize=32, leading=39, spaceAfter=20),
    "cover_text": ParagraphStyle("cover_text", fontName="DuoMind", textColor=colors.HexColor("#D5E6F0"), fontSize=14, leading=21, spaceAfter=12),
    "title": ParagraphStyle("title", fontName="DuoMindBold", textColor=NAVY, fontSize=25, leading=30, spaceAfter=14),
    "h2": ParagraphStyle("h2", fontName="DuoMindBold", textColor=NAVY, fontSize=17, leading=21, spaceBefore=15, spaceAfter=8, keepWithNext=True),
    "h3": ParagraphStyle("h3", fontName="DuoMindBold", textColor=TEAL, fontSize=11, leading=15, spaceBefore=11, spaceAfter=5, keepWithNext=True),
    "body": ParagraphStyle("body", fontName="DuoMind", textColor=INK, fontSize=9.5, leading=14, spaceAfter=7),
    "note": ParagraphStyle("note", fontName="DuoMind", textColor=MUTED, fontSize=8, leading=11, spaceAfter=5),
    "cell": ParagraphStyle("cell", fontName="DuoMind", textColor=INK, fontSize=7.8, leading=11),
    "table_heading": ParagraphStyle("table_heading", fontName="DuoMindBold", textColor=colors.white, fontSize=7.8, leading=11),
}

STATUS = {
    "not_validated": ("Analyse Groq non validée", "Groq analysis failed validation"),
    "unavailable": ("Analyse Groq indisponible", "Groq analysis unavailable"),
    "insufficient_data": ("Données insuffisantes", "Insufficient data"),
}
REASONS = {
    "validation_failed": ("Le contrôle automatique a rejeté la réponse.", "The automatic check rejected the response."),
    "groq_not_configured": ("La clé Groq est absente du backend.", "The backend has no configured Groq key."),
    "groq_rate_limit": ("Le quota Groq a été atteint.", "The Groq quota was reached."),
    "groq_timeout": ("Le délai de réponse Groq a expiré.", "The Groq request timed out."),
    "groq_network": ("La connexion à Groq a échoué.", "The connection to Groq failed."),
    "groq_authentication": ("Groq a refusé l’accès.", "Groq denied access."),
    "groq_request_invalid": ("Groq a refusé le format de la requête.", "Groq rejected the request format."),
    "groq_request_size": ("La requête dépasse la capacité acceptée.", "The request exceeds the accepted size."),
    "groq_model_unavailable": ("Le modèle Groq est indisponible.", "The Groq model is unavailable."),
    "groq_configuration": ("Groq a refusé le modèle ou sa configuration.", "Groq rejected the model or its configuration."),
    "groq_unavailable": ("Le service Groq est indisponible.", "The Groq service is unavailable."),
    "insufficient_data": ("Aucune valeur exploitable dans le périmètre.", "No usable value in the selected scope."),
    "no_verified_sources": ("Aucun fait exploitable n’est lié à une source officielle.", "No usable fact is linked to an official source."),
}
EN_LIMITS = {
    "Données et variations non certifiées ; comparer les dépôts, périodes et retraitements. "
    "Q4 de flux = exercice annuel moins cumul de neuf mois.":
        "Data and changes are uncertified. Compare filings, periods and restatements. "
        "Q4 flows equal the annual amount less the nine-month total.",
    "Les dépôts peuvent contenir des versions ou retraitements différents ; vérifier les sources. "
    "Pour une base nulle ou négative, le pourcentage n'est pas affiché.":
        "Filings may use different reporting versions or restatements. Check the sources. "
        "Percentage changes require a positive base value.",
    "Calcul par différence de dépôts : les versions comptables et retraitements "
    "doivent être rapprochés avant comparaison ou certification.":
        "This value is calculated from multiple filings. Reconcile reporting versions and restatements "
        "before comparison or certification.",
}
TOPICS = {
    "comparison": ("Comparaison financière", "Financial comparison"),
    "trend": ("Évolution historique", "Historical trends"),
    "watch": ("Points de vigilance", "Points to monitor"),
    "conclusion": ("Conclusion financière", "Financial conclusion"),
}


def _text(value) -> str:
    return escape(str(value).replace("\u202f", "\u00a0").replace("→", "->").replace("−", "–"))


def _paragraph(value, style: str = "body") -> Paragraph:
    return Paragraph(_text(value), STYLES[style])


def _link(source: Source, english: bool) -> str:
    issuer = urlsplit(source.url or "").hostname == "investor.bankofamerica.com"
    reference = source.accession or "SEC"
    if issuer:
        label = "Bank publication" if english else "Publication de la banque"
        reference = f"{source.accession} · {label}" if source.accession else label
    name = _text(f"{source.bank} · {reference}")
    return f'<link href="{escape(source.url, quote=True)}" color="#08778D">{name}</link>' if source.url else name


def _table(headers, rows, widths) -> LongTable:
    cells = [[_paragraph(item, "table_heading") for item in headers]]
    cells.extend([_paragraph(item if item is not None else "—", "cell") for item in row] for row in rows)
    result = LongTable(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PAPER]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LINEBELOW", (0, -1), (-1, -1), .5, LINE),
    ]))
    return result


class FinancialChart(Flowable):
    """Vector chart with gaps for absent values and a signed baseline for snapshots."""

    def __init__(self, rows: list[Record], banks: list[str], english: bool, restricted: bool, links=None):
        super().__init__()
        self.rows, self.banks, self.english, self.restricted = rows, banks, english, restricted
        self.links = links
        self.height = 169

    def wrap(self, availableWidth, availableHeight):
        self.width = availableWidth
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        periods = sorted({row.period for row in self.rows}, key=period_key)
        temporal = len(periods) > 1
        unit = self.rows[0].unit
        divisor = Decimal("1e9") if unit == "USD" else Decimal(1)
        values = {(row.bank, row.period): row.value / divisor if row.value is not None else None for row in self.rows}
        non_missing = [value for value in values.values() if value is not None]
        low, high = min(non_missing), max(non_missing)
        if temporal and low == high:
            padding = max(abs(high) / 10, Decimal(".01"))
            low, high = low - padding, high + padding
        elif not temporal:
            low, high = min(low, 0), max(high, 0)
        rough = (high - low) / 4 or Decimal(".01")
        scale = Decimal(10) ** rough.adjusted()
        tick_width = next(scale * factor for factor in (1, 2, Decimal("2.5"), 5, 10) if scale * factor >= rough)
        low = (low / tick_width).to_integral_value(rounding=ROUND_FLOOR) * tick_width
        high = (high / tick_width).to_integral_value(rounding=ROUND_CEILING) * tick_width
        if high == low:
            high += tick_width
        left, right, bottom, top = 65, self.width - 20, 40, 130
        canvas.setFillColor(PAPER)
        canvas.roundRect(0, 4, self.width, 159, 8, stroke=0, fill=1)
        canvas.setFont("DuoMind", 7.4)
        canvas.setFillColor(MUTED)
        chart_unit = ("USD billions" if self.english else "Md USD") if unit == "USD" else display_unit(unit)
        canvas.drawString(left, 144, chart_unit)

        def y(value: Decimal) -> float:
            return bottom + float((value - low) / (high - low)) * (top - bottom)

        for index in range(int((high - low) / tick_width) + 1):
            tick = low + tick_width * index
            axis_y = y(tick)
            canvas.setStrokeColor(LINE)
            canvas.line(left, axis_y, right, axis_y)
            canvas.setFillColor(MUTED)
            canvas.drawRightString(left - 5, axis_y - 2, number(tick, self.english, max(2, -tick_width.normalize().as_tuple().exponent)).replace("\u202f", "\u00a0"))
        if low < 0 < high:
            canvas.setStrokeColor(MUTED)
            canvas.line(left, y(Decimal(0)), right, y(Decimal(0)))

        if temporal:
            step = (right - left) / (len(periods) - 1)
            for index, bank in enumerate(self.banks):
                paint = PALETTE[BANK_ORDER.index(bank)]
                canvas.setStrokeColor(paint)
                canvas.setFillColor(paint)
                canvas.setLineWidth(1.4)
                prior = None
                for column, period in enumerate(periods):
                    value = values.get((bank, period))
                    if value is None:
                        prior = None
                        continue
                    x, point_y = left + step * column, y(value)
                    if prior is not None and (not self.restricted if self.links is None else
                                              (bank, periods[column - 1], period) in self.links):
                        canvas.line(*prior, x, point_y)
                    canvas.circle(x, point_y, 2.4, stroke=0, fill=1)
                    prior = (x, point_y)
            tick_step = max(1, (len(periods) + 8) // 9)
            canvas.setFillColor(MUTED)
            for index in range(0, len(periods), tick_step):
                year, quarter = period_key(periods[index])
                tick_label = f"{'Q' if self.english else 'T'}{quarter} {str(year)[-2:]}" if quarter else str(year)
                canvas.drawCentredString(left + step * index, 27, tick_label)
        else:
            step = (right - left) / len(self.banks)
            for index, bank in enumerate(self.banks):
                value = values.get((bank, periods[0]))
                x = left + step * (index + .5)
                canvas.setFillColor(PALETTE[BANK_ORDER.index(bank)])
                if value is not None:
                    baseline, end = y(Decimal(0)), y(value)
                    if self.restricted or value == 0:
                        canvas.circle(x, end, 3, stroke=0, fill=1)
                    else:
                        width = min(34, step * .55)
                        canvas.rect(x - width / 2, min(baseline, end), width, abs(end - baseline), stroke=0, fill=1)
                canvas.setFillColor(MUTED)
                canvas.drawCentredString(x, 25, bank)
        if temporal:
            x = left
            for index, bank in enumerate(self.banks):
                canvas.setFillColor(PALETTE[BANK_ORDER.index(bank)])
                canvas.circle(x, 13, 2.4, stroke=0, fill=1)
                canvas.setFillColor(MUTED)
                canvas.drawString(x + 6, 10.5, bank)
                x += 46


def _labels(en: bool) -> tuple[str, ...]:
    return ("Bank", "Period", "Metric", "Value", "Unit", "Quality") if en else (
        "Banque", "Période", "Indicateur", "Valeur", "Unité", "Qualité")


def _data_table(rows: list[Record], en: bool) -> LongTable:
    def labels(row):
        name = metric_label(row.metric, en)
        if row.metric == "roa" and row.status in {"documented_review_required", "published"}:
            name = "Published return on assets" if en else "Rendement des actifs publié"
        value = None if row.value is None else number(row.value, en, 2 if row.unit in RATIO_UNITS else 3)
        if row.value is None:
            status = "Unavailable" if en else "Indisponible"
        elif "review" in row.status.lower() or "verifier" in row.status.lower():
            status = "Review required" if en else "À vérifier"
        elif row.sources:
            status = "Documented value" if en else "Valeur documentée"
        else:
            status = "Source unavailable" if en else "Source indisponible"
        return row.bank, period_label(row.period, en), name, value, display_unit(row.unit), status
    return _table(_labels(en), (labels(row) for row in rows), [49, 66, 128, 104, 41, 115])


def _status(data: ReportData, result: InsightsResult) -> list[Flowable]:
    en = data.english
    label = result.provenance["label"]["en" if en else "fr"]
    if result.origin in {"groq", "ollama"}:
        role = ("Groq selection model" if en else "Modèle de sélection Groq") if result.origin == "groq" else ("Local writer" if en else "Rédacteur local")
        label += f" · {role} ({result.model})"
    lines = [_paragraph(label, "note")]
    if result.origin in {"groq", "ollama"}:
        coverage, available = len(data.groq_coverage(result)), len(data.documented_metrics)
        if coverage < available:
            lines.append(_paragraph(
                f"The cited financial facts cover {coverage} of {available} documented indicators." if en else
                f"Les faits financiers cités couvrent {coverage} des {available} indicateurs documentés.", "note"))
    if result.refresh_reason in REASONS:
        lines.append(_paragraph(REASONS[result.refresh_reason][en], "note"))
    if result.status != "validated":
        lines.append(_paragraph(STATUS[result.status][en], "note"))
    if result.reason in REASONS:
        lines.append(_paragraph(REASONS[result.reason][en], "note"))
    if result.validation.get("corrected"):
        lines.append(_paragraph("Validated after one automatic correction." if en else "Validée après une correction automatique.", "note"))
    lines.extend(_paragraph(row["text"], "note") for row in result.peer_context)
    return lines


def _narrative(result: InsightsResult, en: bool, *, executive: bool = True) -> list[Flowable]:
    selected = [paragraph for paragraph in result.narrative if paragraph.topic != "conclusion"
                and (paragraph.topic == "overview") == executive]
    story = []
    if selected and executive and result.origin == "deterministic":
        story.append(_paragraph("Deterministic commentary" if en else "Commentaire déterministe", "note"))
    topic = None
    for paragraph in selected:
        if paragraph.topic != topic and paragraph.topic in TOPICS:
            story.append(_paragraph(TOPICS[paragraph.topic][en], "h2"))
        suffix = " [" + ", ".join(paragraph.fact_ids) + "]" if result.origin in {"groq", "ollama"} else ""
        story.append(_paragraph(paragraph.text + suffix))
        if result.writing_provider:
            story.append(_paragraph(paragraph.writer, "note"))
        topic = paragraph.topic
    return story


def _conclusion(data: ReportData, result: InsightsResult) -> list[Flowable]:
    en = data.english
    if result.origin in {"groq", "ollama"}:
        authored = [p for p in result.narrative if p.topic == "conclusion"]
        if authored:
            return [_paragraph(TOPICS["conclusion"][en], "h2"),
                    *(_paragraph(p.text + " [" + ", ".join(p.fact_ids) + "]") for p in authored)]
    quality = data.primary.quality
    if not data.documented_metrics:
        text = ("The selected scope has no usable financial values." if en else
                "Le périmètre retenu ne contient aucune valeur financière exploitable.")
    elif quality["comparisons_restricted"]:
        text = ("Read each bank’s results within its reported scope. Comparison is limited to values with compatible "
                "periods and accounting definitions." if en else
                "Chaque banque doit être lue dans son périmètre de publication. La comparaison se limite aux valeurs "
                "dont les périodes et les définitions comptables sont compatibles.")
    elif quality["missing"]:
        text = ("The available observations describe the selected period. The missing values limit the analysis of "
                "trends and differences." if en else
                "Les observations disponibles décrivent la période retenue. Les valeurs manquantes limitent la lecture "
                "des évolutions et des écarts.")
    else:
        text = ("The selected values are available. The filing references identify the reporting basis for the observations "
                "and comparisons in this report." if en else
                "Les valeurs sélectionnées sont renseignées. Les références des dépôts permettent de vérifier la base "
                "de publication des observations et des comparaisons présentées.")
    return [_paragraph(TOPICS["conclusion"][en], "h2"),
            _paragraph("Deterministic reading of the report" if en else "Lecture déterministe du rapport", "note"),
            _paragraph(text)]


def _chart_groups(story: list, data: ReportData, collection: Collection, result: InsightsResult | None, restricted: bool):
    en = data.english
    groups = defaultdict(list)
    defaults = FinancialAnalysisAgent().chart_defaults(collection, en)
    for row in collection.records:
        groups[row.metric].append(row)
    for metric, metric_rows in groups.items():
        heading = _paragraph(metric_label(metric, en), "h3")
        block = [heading]
        if any(record.value is not None for record in metric_rows):
            periods = sorted({r.period for r in metric_rows}, key=period_key)
            changes = [c for c in collection.comparisons if c.first.metric == metric and not c.review_required]
            links = {(c.first.bank, c.first.period, c.second.period) for c in changes
                     if c.first.bank == c.second.bank}
            pairs = {(c.first.period, frozenset((c.first.bank, c.second.bank))) for c in changes if c.kind == "gap"}
            populated = {(r.bank, r.period) for r in metric_rows if r.value is not None}
            if len(periods) == 1:
                limited = any((periods[0], frozenset(pair)) not in pairs for pair in combinations(data.scope.banks, 2))
            else:
                limited = any((bank, first, last) not in links for bank in data.scope.banks
                              for first, last in zip(periods, periods[1:])
                              if (bank, first) in populated and (bank, last) in populated)
            chart = FinancialChart(metric_rows, data.scope.banks, en, limited, links)
            block.append(chart)
            if limited:
                block.append(_paragraph("Comparability unconfirmed. Isolated observations are shown." if en else
                                        "Comparabilité non établie. Les observations concernées sont représentées par des points isolés.", "note"))
        narrative = result.chart_narratives.get(metric, []) if result else []
        if narrative:
            block.append(_paragraph(result.chart_provenance[metric]["label"]["en" if en else "fr"], "note"))
            block.extend(_paragraph(p.text + " [" + ", ".join(p.fact_ids) + "]") for p in narrative[:1])
        elif metric in defaults:
            label = (result.chart_provenance.get(metric) if result else None)
            block.append(_paragraph(label["label"]["en" if en else "fr"] if label else
                                    ("Deterministic reading of the chart" if en else "Lecture déterministe du graphique"), "note"))
            block.append(_paragraph(" ".join(item.text for item in defaults[metric])))
        else:
            block.append(_paragraph("Insufficient data for this indicator." if en else "Données insuffisantes pour cet indicateur.", "note"))
        if result:
            for row in result.series_context.get(metric, []):
                block.append(_paragraph(row["text"], "note"))
        story.append(KeepTogether(block))


def _evidence_sections(story: list, data: ReportData, result: InsightsResult, sources: list[Source]):
    en = data.english
    story.append(_paragraph("Data quality and limitations" if en else "Qualité et limites", "h2"))
    if data.primary.quality["missing"]:
        count = data.primary.quality["missing"]
        story.append(_paragraph(f"Unavailable values in this scope ({count})." if en else f"Valeurs indisponibles dans ce périmètre ({count})."))
    elif data.primary.quality["available"]:
        story.append(_paragraph("All selected data fields have values." if en else "Les champs de données sélectionnés sont renseignés.", "note"))
    if data.primary.quality["comparisons_restricted"]:
        story.append(_paragraph("Comparability is restricted by the quality of the available evidence." if en else
                                "Les preuves disponibles limitent certaines comparaisons."))
    limits = list(dict.fromkeys([*data.primary.limits, *data.warnings, *(w for section in data.supplements for w in section.data.limits)]))
    for limit in limits:
        message = EN_LIMITS.get(limit, limit) if en else limit
        message = message.replace("concept non publié pour", "concept non identifié dans les sources exploitées pour")
        story.append(_paragraph(message, "note"))
    if result.hypotheses:
        story.append(_paragraph("Hypotheses to verify" if en else "Hypothèses à vérifier", "h3"))
        story.extend(_paragraph(hypothesis, "note") for hypothesis in result.hypotheses)
    has_issuer_reference = any(urlsplit(source.url or "").hostname == "investor.bankofamerica.com" for source in sources)
    if has_issuer_reference:
        title = "SEC and bank publications" if en else "Dépôts SEC et publications bancaires"
    else:
        title = "Official SEC references" if en else "Références officielles SEC"
    references = [_paragraph(title, "h2")]
    if not sources:
        references.append(_paragraph("No cited filing in this report." if en else "Aucun dépôt cité dans ce rapport.", "note"))
    canonical = {}
    for source in sources:
        if source.url and source.url.endswith("/"):
            children = [s for s in sources if s.bank == source.bank and s.accession == source.accession
                        and s.url and s.url != source.url and s.url.startswith(source.url)]
            if len(children) == 1:
                canonical[source] = children[0]
    bindings = defaultdict(list)
    if result.origin in {"groq", "ollama"}:
        for observation in result.insights:
            for source in observation.sources:
                bindings[canonical.get(source, source)].append(observation.fact_id)
    for source in dict.fromkeys(canonical.get(reference, reference) for reference in sources):
        ids = bindings[source]
        suffix = " · [" + ", ".join(dict.fromkeys(ids)) + "]" if ids else ""
        references.append(Paragraph(_link(source, en) + _text(suffix), STYLES["body"]))
    story.append(KeepTogether(references))


def _ai_story(data: ReportData, result: InsightsResult) -> list[Flowable]:
    en = data.english
    date = data.generated_at.strftime("%Y-%m-%d" if en else "%d/%m/%Y")
    story = [_paragraph("AI Financial Insights" if en else "Analyses financières IA", "title"),
             _paragraph(f"{data.bank_title} · {data.period_title} · {date}"), *_status(data, result)]
    if result.origin in {"groq", "ollama"}:
        story.extend(_narrative(result, en))
        story.extend(_narrative(result, en, executive=False))
        if result.chart_narratives:
            story.append(_paragraph("Indicator interpretations" if en else "Interprétations par indicateur", "h2"))
            for metric, paragraphs in result.chart_narratives.items():
                story.append(KeepTogether([_paragraph(metric_label(metric, en), "h3"),
                    *(_paragraph(p.text + " [" + ", ".join(p.fact_ids) + "]") for p in paragraphs)]))
    else:
        story.extend(_narrative(result, en))
    story.append(KeepTogether(_conclusion(data, result)))
    sources = list(dict.fromkeys(source for item in result.insights for source in item.sources))
    _evidence_sections(story, data, result, sources)
    return story


def _full_story(data: ReportData, result: InsightsResult) -> list[Flowable]:
    en = data.english
    title = "Comparative financial report" if en else "Rapport financier comparatif"
    if len(data.scope.banks) == 1:
        title = "Financial report" if en else "Rapport financier"
    if data.global_scope:
        title = "Global financial report" if en else "Rapport financier global"
    edition = ("All available indicators" if en else "Ensemble des indicateurs disponibles") if data.global_scope else (
        "Active selection" if en else "Sélection active")
    date = data.generated_at.strftime("%Y-%m-%d" if en else "%d/%m/%Y")
    story = [Spacer(1, 133), _paragraph("DuoMind Finance Intelligence", "cover_brand"),
             _paragraph(title, "cover_title"), _paragraph(data.bank_title, "cover_text"),
             _paragraph(data.period_title, "cover_text"), _paragraph(edition, "cover_text"), _paragraph(f"{'Generated' if en else 'Généré le'} {date}", "cover_text"), PageBreak()]
    story.append(_paragraph("Executive summary" if en else "Résumé exécutif", "title"))
    quality = data.primary.quality
    avail, missing = quality["available"], quality["missing"]
    metric_count = len(data.documented_metrics)
    story.append(_paragraph(f"{data.bank_title} · {data.period_title}"))
    story.append(_paragraph(f"Indicators with data ({metric_count}) · Available values ({avail}) · Missing values ({missing})." if en else
                            f"Indicateurs documentés ({metric_count}) · Valeurs disponibles ({avail}) · Valeurs indisponibles ({missing})."))
    story.extend(_status(data, result))
    story.extend(_narrative(result, en))
    rows = data.primary.collection.records
    story.append(_paragraph("Selected indicators" if en else "Indicateurs sélectionnés", "h2"))
    if rows:
        _chart_groups(story, data, data.primary.collection, result, quality["comparisons_restricted"])
        story.append(_paragraph("Financial data" if en else "Données financières", "h2"))
        story.append(_data_table(rows, en))
    for section in data.supplements:
        section_rows = section.data.collection.records
        story.append(_paragraph(section.title[en], "h2"))
        if section_rows:
            if section.title[0] == "Repère historique":
                _chart_groups(story, data, section.data.collection, None, section.data.quality["comparisons_restricted"])
            story.append(_data_table(section_rows, en))
        else:
            story.append(_paragraph("No records in this scope." if en else "Aucune donnée dans ce périmètre.", "note"))
    story.extend(_narrative(result, en, executive=False))
    story.append(KeepTogether(_conclusion(data, result)))
    _evidence_sections(story, data, result, data.sources)
    story.append(_paragraph("Methodology and traceability" if en else "Méthodologie et traçabilité", "h2"))
    story.append(_paragraph("DuoMind reuses its SEC XBRL and filing readers, published-ratio references and Python calculation methods. "
                            "Charts use the reported scope. USD chart values are scaled to billions and missing values create gaps. "
                            "When Groq participates, it selects referenced facts. Python renders financial statements and verifies their supporting evidence." if en else
                            "DuoMind réutilise ses lecteurs SEC XBRL et de dépôts, ses références de ratios publiés et ses calculs Python. "
                            "Les graphiques suivent le périmètre indiqué. Les montants sont exprimés en milliards de dollars sur les graphiques "
                            "et les absences interrompent les séries. Lorsque Groq intervient, il sélectionne des faits référencés. "
                            "Le backend contrôle le texte et restitue les chiffres et les sources."))
    trace = " · ".join(dict.fromkeys(f"{entry['agent']} / {entry['status']}" for entry in data.traces))
    story.append(_paragraph(f"{data.trace_id} · {trace}", "note"))
    return story


def export_pdf(data: ReportData, result: InsightsResult, *, ai_only: bool) -> bytes:
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=47, bottomMargin=46,
                            title=data.filename("ai-pdf" if ai_only else "global-pdf" if data.global_scope else "full-pdf"), author="DuoMind Finance Intelligence")

    def page(canvas, document):
        width, height = A4
        canvas.saveState()
        if document.page == 1 and not ai_only:
            canvas.setFillColor(NAVY)
            canvas.rect(0, 0, width, height, stroke=0, fill=1)
            canvas.setFillColor(CYAN)
            canvas.rect(40, height - 115, 65, 3, stroke=0, fill=1)
        else:
            canvas.setFillColor(NAVY)
            canvas.rect(0, height - 7, width, 7, stroke=0, fill=1)
        canvas.setFont("DuoMind", 8)
        canvas.setFillColor(CYAN if document.page == 1 and not ai_only else MUTED)
        canvas.drawString(40, 25, "DuoMind Finance Intelligence")
        canvas.drawRightString(width - 40, 25, f"{document.page:02d}")
        canvas.restoreState()

    story = _ai_story(data, result) if ai_only else _full_story(data, result)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return output.getvalue()
