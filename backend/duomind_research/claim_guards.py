"""Garde-fous supplémentaires du vérificateur de claims (étape 52).

Additif et en lecture seule : aucun calcul financier, aucune écriture, aucun appel SEC.
Ces règles s'ajoutent à ClaimVerifier ; elles ne retirent aucun contrôle existant.

Trous comblés (constatés par test adverse sur des textes synthétiques) :
  1. un nombre qui appartient à un AUTRE agrégat de la même citation ;
  2. une phrase qui ne nomme pas le concept demandé ;
  3. un nombre rattaché à la mauvaise année quand la citation contient plusieurs années ;
  4. une phrase sans année alors que la citation est ambiguë.

Politique : fail closed. Une affirmation rejetée ici retombe sur le repli extractif ;
elle n'est jamais « réparée » automatiquement. Un contrôle textuel reste distinct
d'une validation sémantique indépendante.
"""
from __future__ import annotations

import re

from .grounded_pipeline import RE_NUM, RE_YEAR, Claim, ClaimVerifier, normalize, numeric_value
from .agents import Evidence

# Termes de la citation (anglais SEC) et de la phrase (anglais ou français).
QUOTE_TERMS = {
    "net interest income": ("net interest income", "nii"),
    "net interest margin": ("net interest margin", "net interest yield", "net yield on average", "nim"),
    "common equity tier 1": ("common equity tier 1", "cet1", "cet 1"),
}
CLAIM_TERMS = {
    "net interest income": QUOTE_TERMS["net interest income"] + (
        "revenu net d'intérêts", "revenus nets d'intérêts", "produit net d'intérêts",
        "produits nets d'intérêts"),
    "net interest margin": QUOTE_TERMS["net interest margin"] + (
        "marge nette d'intérêt", "marge d'intérêt nette", "marge nette d'intérêts"),
    "common equity tier 1": QUOTE_TERMS["common equity tier 1"],
}
# Mots tolérés entre le libellé et le nombre ; tout autre mot rompt le lien (fail closed).
GAP_WORDS = frozenset("""
reported managed basis fully taxable equivalent fte tax was were is are of at to approximately
about for the a an year ended december in on increased decreased up down from by net interest
income margin yield rate rates excluding markets gaap non million millions billion billions
thousand thousands dollars usd percent bps points average a b c d e
""".split())
MAX_GAP_BEFORE = 120   # libellé -> nombre (ligne de tableau ou phrase)
MAX_GAP_AFTER = 40     # nombre -> libellé (« 12 million of net interest income »)
_WORD = re.compile(r"[a-zàâçéèêëîïôûùüÿœ][a-zàâçéèêëîïôûùüÿœ'’-]*")


def _spans(text: str, terms: tuple[str, ...]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for term in terms:
        pattern = r"(?<![\w])" + re.escape(normalize(term)) + r"(?![\w])"
        found += [(m.start(), m.end()) for m in re.finditer(pattern, text)]
    return found


def _gap_ok(gap: str, limit: int) -> bool:
    if len(gap) > limit or re.search(r"\.\s", gap):
        return False
    return all(word in GAP_WORDS for word in _WORD.findall(gap))


def _bound_to_concept(match: re.Match, quote: str, terms: tuple[str, ...]) -> bool:
    for start, end in _spans(quote, terms):
        if end <= match.start() and _gap_ok(quote[end:match.start()], MAX_GAP_BEFORE):
            return True
        if start >= match.end() and _gap_ok(quote[match.end():start], MAX_GAP_AFTER):
            return True
    return False


def _is_year_token(token: str, years: set[str]) -> bool:
    value, is_pct = numeric_value(token)
    return (not is_pct and value is not None and value == value.to_integral_value()
            and str(int(value)) in years)


class HardenedClaimVerifier(ClaimVerifier):
    """ClaimVerifier + ancrage concept/nombre + alignement année/nombre."""

    def check(self, claim: Claim, evidences: list[Evidence], question: str,
              expected_bank: str | None, expected_year: int | None) -> tuple[bool, str]:
        ok, reason = super().check(claim, evidences, question, expected_bank, expected_year)
        if not ok:
            return ok, reason
        concept = self.concept(question)
        text, quote = normalize(claim.text), normalize(claim.evidence_quote)
        if concept and not _spans(text, CLAIM_TERMS[concept]):
            return False, "CONCEPT_NOT_IN_CLAIM"
        claim_years = set(RE_YEAR.findall(text))
        quote_years = [(m.start(), m.group()) for m in RE_YEAR.finditer(quote)]
        ambiguous_quote = len({year for _, year in quote_years}) >= 2
        if (expected_year or ambiguous_quote) and not claim_years:
            return False, "PERIOD_NOT_STATED_IN_CLAIM"
        for token in (t for t in (m.group() for m in RE_NUM.finditer(claim.text))
                      if not _is_year_token(t, claim_years)):
            target = numeric_value(token)
            if target[0] is None:
                continue
            candidates = [m for m in RE_NUM.finditer(quote) if numeric_value(m.group()) == target]
            if candidates and not any(self._anchored(m, quote, concept, claim_years,
                                                     quote_years, ambiguous_quote)
                                      for m in candidates):
                return False, "NUMBER_NOT_ANCHORED_TO_CONCEPT_OR_PERIOD"
        return True, "QUOTE_NUMBER_CONCEPT_PERIOD_CHECKS_PASSED"

    @staticmethod
    def _anchored(match: re.Match, quote: str, concept: str | None, claim_years: set[str],
                  quote_years: list[tuple[int, str]], ambiguous_quote: bool) -> bool:
        if concept and not _bound_to_concept(match, quote, QUOTE_TERMS[concept]):
            return False
        if ambiguous_quote and claim_years:
            nearest = min(quote_years, key=lambda item: min(abs(item[0] - match.start()),
                                                            abs(item[0] - match.end())))[1]
            if nearest not in claim_years:
                return False
        return True
