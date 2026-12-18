"""Publication terminology used to retrieve and label passages, never to score a bank."""
import re
import unicodedata

from .passages import matching_spans

RISK_TERMS = {
    "credit": ("credit risk",),
    "market": ("market risk",),
    "liquidity": ("liquidity risk",),
    "operational": ("operational risk",),
    "cybersecurity": ("cybersecurity risk", "cyber risk", "cybersecurity threats"),
    "regulatory": ("regulatory risk", "regulatory changes"),
    "interest_rate": ("interest rate risk",),
    "capital": ("capital risk", "capital adequacy"),
}

_ALIASES = {
    "credit": ("credit",), "market": ("market", "marche"),
    "liquidity": ("liquidity", "liquidite"), "operational": ("operational", "operationnel"),
    "cybersecurity": ("cybersecurity", "cybersecurite", "cyber"),
    "regulatory": ("regulatory", "reglementaire", "reglementation"),
    "interest_rate": ("interest rate", "taux d'interet"), "capital": ("capital",),
}


def literal_query(phrases: tuple[str, ...]) -> str:
    """Build an FTS expression from validated literal words, never user syntax."""
    return " OR ".join(f'"{phrase}"' for phrase in phrases
                       if re.fullmatch(r"[a-z0-9]+(?:[ -][a-z0-9]+)*", phrase, re.I))


def risk_category(question: str) -> str | None:
    plain = "".join(c for c in unicodedata.normalize("NFKD", question.casefold()) if not unicodedata.combining(c)).replace("’", "'")
    if not re.search(r"\bris(?:k|qu)", plain):
        return None
    found = [key for key, patterns in _ALIASES.items() if any(re.search(r"\b" + p + r"s?\b", plain) for p in patterns)]
    return found[0] if len(found) == 1 else None


def risk_phrases(question: str, category: str | None = None) -> tuple[str, ...]:
    category = category or risk_category(question)
    if category:
        return RISK_TERMS[category]
    if re.search(r"\bris(?:k|qu)", question, re.I):
        return ("risk factors", *(p for group in RISK_TERMS.values() for p in group))
    return ()


def sentences(excerpt: str, phrases: tuple[str, ...]) -> list[str]:
    return [excerpt[start:end] for start, end in matching_spans(excerpt, phrases, limit=450)]


def risk_facets(quote: str) -> list[str]:
    """Lexical labels on the literal evidence, not inferred consequences or ratings."""
    markers = {
        "exposure": r"\bexpos(?:ed|ure|ures)\b",
        "consequence": r"\b(?:can|could|may|might|potential(?:ly)?)\b[^.!?]{0,110}\b(?:loss(?:es)?|adverse|impact|damage|costs|reduced liquidity)\b",
        "management": r"\b(?:mitigat\w*|monitor\w*|manag(?:e|es|ed|ing)|risk limits)\b",
    }
    return [k for k, pattern in markers.items() if re.search(pattern, quote, re.I)] or ["risk_description"]
