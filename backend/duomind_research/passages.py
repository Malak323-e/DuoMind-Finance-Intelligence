"""Conservative sentence boundaries over verbatim text in the existing index."""
from dataclasses import dataclass
import re


_TERMINATOR = re.compile(r"[.!?][\"”’')\]]*(?=\s|$)")
_ABBREVIATION = re.compile(r"(?:\b(?:[A-Za-z]\.){1,}|\b(?:Inc|Corp|Co|Mr|Ms|Dr|No|vs|etc)\.)$", re.I)
_SENTENCE_START = re.compile(r"\s+(?:The|We|Our|This|These|They|Many|However|It)\s")
_PERFORMANCE = re.compile(r"financial performance|financial results|net income|earnings performance|"
                          r"performance financ|resultat net|resultats financiers|profitab|rentabil", re.I)
FINANCIAL_SECTIONS = ("management's discussion and analysis", "management’s discussion and analysis",
                      "earnings performance", "financial results", "financial review", "results of operations")
RISK_SECTIONS = ("risk factors", "risk management", "quantitative and qualitative disclosures about market risk",
                 "management's discussion and analysis", "management’s discussion and analysis")
_CROSS_REFERENCE = re.compile(r"\b(?:see|refer to)\b.{0,110}\b(?:page\s+\d+|item\s+\d+|section|discussion|risk management)\b", re.I)
_DRIVER = re.compile(r"\b(?:due to|driven by|reflecting|attributable to|partially offset by)\b", re.I)
_SUBSTANCE = re.compile(r"\b(?:expos\w*|concentrat\w*|counterpart\w*|loss\w*|limit\w*|hedg\w*|stress\w*|monit\w*|mitigat\w*|sensitiv\w*|control\w*|default\w*|delinquen\w*|risk management)\b", re.I)
_GENERIC = re.compile(r"^.{0,50}\b(?:risk is (?:the risk|defined|composed)|risk refers to|may be exposed to various|factors may affect)\b", re.I)


@dataclass(frozen=True)
class RankedSpan:
    start: int
    end: int
    score: int
    anchor: str


def performance_phrases(question: str) -> tuple[str, ...]:
    plain = question.lower().replace("é", "e")
    if not _PERFORMANCE.search(plain):
        return ()
    if re.search(r"net income|resultat net", plain):
        return ("net income",)
    return ("earnings performance", "financial results", "results of operations", "net income")


def asks_for_income_drivers(question: str) -> bool:
    plain = question.casefold().replace("é", "e")
    return bool(re.search(r"\b(?:net income|resultat net)\b", plain)
                and re.search(r"\b(?:why|pourquoi|drivers?|factors?|facteurs?|causes?|comment expliquer)\b", plain))


def explains_income_change(quote: str) -> bool:
    return bool(re.search(r"\bnet income\b.{0,80}\b(?:increased|decreased|rose|fell|was higher|was lower)\b",
                          quote, re.I) and _DRIVER.search(quote))


def sentence_spans(excerpt: str, limit: int = 900):
    """Skip the first fragment because a stored chunk may start mid-sentence."""
    start = None
    for m in _TERMINATOR.finditer(excerpt):
        mark = m.start()
        if (excerpt[mark] == "." and _ABBREVIATION.search(excerpt[max(0, mark - 18):mark + 1])
                and not _SENTENCE_START.match(excerpt, m.end())):
            continue
        if excerpt[mark] == "." and mark and excerpt[mark - 1].isdigit() and re.match(r"\s*\d", excerpt[m.end():]):
            continue
        end = m.end()
        if start is not None and 20 <= end - start <= limit:
            first = excerpt[start:end].lstrip('"“‘(')
            if (first[:1].isupper() and re.search(r"[a-z]{3}", first)
                    and first.count("(") == first.count(")")
                    and not re.search(r"\b(?:Company|Corporation)\s+\d+\s+(?:Earnings Performance|Financial Review)", first, re.I)
                    and not re.search(r"\bTable\s+\d+\s*:", first)):
                yield start, end
        while end < len(excerpt) and excerpt[end].isspace():
            end += 1
        start = end


def matching_spans(excerpt: str, phrases: tuple[str, ...], limit: int = 900):
    for start, end in sentence_spans(excerpt, limit):
        text = excerpt[start:end].casefold()
        if not phrases or any(phrase in text for phrase in phrases):
            yield start, end


def ranked_spans(excerpt: str, phrases: tuple[str, ...], *, risk: bool, limit: int = 465) -> list[RankedSpan]:
    """Rank topical complete sentences. Section wording is a signal, not a verified boundary."""
    sections = RISK_SECTIONS if risk else FINANCIAL_SECTIONS
    prior = excerpt.casefold()
    ranked = []
    for start, end in matching_spans(excerpt, phrases, limit):
        quote = excerpt[start:end]
        plain = quote.casefold()
        if _CROSS_REFERENCE.search(quote) or len(quote.split()) < 10:
            continue
        # Ignore consecutive table cells that occasionally survive the HTML flattening.
        if re.search(r"(?:\b\d[\d,.]*\s+){4,}\d", quote):
            continue
        context = prior[max(0, start - 650):start] + plain[:100]
        section = any(title in context for title in sections)
        score = 2 * section + (2 if 90 <= end - start <= 375 else 0)
        if risk:
            # A topic heading is searchable context, not a financial assertion.
            if _GENERIC.search(quote) or not _SUBSTANCE.search(quote):
                continue
            score += min(4, len({m.group().casefold() for m in _SUBSTANCE.finditer(quote)}))
            score -= 4 * bool(_GENERIC.search(quote))
        else:
            score += 8 * explains_income_change(quote) + 5 * bool(_DRIVER.search(quote))
            score += 3 * bool(re.search(r"\bnet income (?:for \d{4} was|increased|decreased)", plain))
        anchor = next((term for term in phrases if term in plain and term != "risk factors"), "")
        if risk and not anchor:
            score -= 3
        ranked.append(RankedSpan(start, end, score, anchor))
    return sorted(ranked, key=lambda span: span.score, reverse=True)


def fingerprint(quote: str) -> frozenset[tuple[str, str, str]]:
    words = re.findall(r"\w+", quote.casefold())
    return frozenset(zip(words, words[1:], words[2:]))


def near_duplicate(first: frozenset, second: frozenset) -> bool:
    return bool(first and second and len(first & second) >= 0.72 * min(len(first), len(second)))
