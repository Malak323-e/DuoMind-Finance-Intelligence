"""Tests hors ligne : textes synthétiques, aucun chiffre officiel."""
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from duomind_research.agents import Evidence
from duomind_research.claim_guards import HardenedClaimVerifier
from duomind_research.grounded_pipeline import Claim, StructuredOllamaClient

SAME_SENTENCE = "TEST ONLY net interest income was 11 million dollars while total deposits were 22 million dollars."
TWO_YEARS = "TEST ONLY net interest income: 2025 11 million dollars; 2024 22 million dollars."
PROSE = "TEST ONLY net interest income was 11 million dollars, up from 22 million dollars in 2024, for 2025."


def check(text, quote, question="JPM net interest income 2025"):
    ev = Evidence("S1", "JPM", 2025, "T.html", "x", None, "0" * 64, "10-K", 1, quote)
    return HardenedClaimVerifier().check(Claim(evidence_quote=quote, text=text, source_id="S1"),
                                         [ev], question, "JPM", 2025)


class HardenedTests(unittest.TestCase):
    def test_good_claim_passes(self):
        self.assertTrue(check("Le net interest income 2025 est de 11 million dollars.", SAME_SENTENCE)[0])

    def test_number_of_another_aggregate_rejected(self):
        self.assertEqual(check("Le net interest income 2025 est de 22 million dollars.", SAME_SENTENCE)[1],
                         "NUMBER_NOT_ANCHORED_TO_CONCEPT_OR_PERIOD")

    def test_concept_must_be_named_in_claim(self):
        self.assertEqual(check("Les dépôts totaux 2025 sont de 22 million dollars.", SAME_SENTENCE)[1],
                         "CONCEPT_NOT_IN_CLAIM")

    def test_wrong_year_for_number_rejected(self):
        self.assertEqual(check("Le net interest income en 2024 était de 11 million dollars.", TWO_YEARS)[1],
                         "NUMBER_NOT_ANCHORED_TO_CONCEPT_OR_PERIOD")

    def test_right_year_for_number_accepted(self):
        self.assertTrue(check("Le net interest income en 2024 était de 22 million dollars.", TWO_YEARS)[0])
        self.assertTrue(check("Le net interest income en 2025 était de 11 million dollars.", TWO_YEARS)[0])

    def test_year_required_in_claim(self):
        self.assertEqual(check("Le net interest income est de 11 million dollars.", TWO_YEARS)[1],
                         "PERIOD_NOT_STATED_IN_CLAIM")

    def test_comparative_prose_accepted(self):
        ok, reason = check("Le NII 2025 est de 11 million dollars, contre 22 million dollars en 2024.", PROSE)
        self.assertTrue(ok, reason)

    def test_header_style_table_fails_closed(self):
        # Colonnes alignées par en-tête : le LLM ne choisit jamais la colonne (table_evidence s'en charge).
        quote = "TEST ONLY Year ended December 31, 2025 2024 Net interest income reported $ 11 $ 7"
        self.assertFalse(check("Le net interest income 2025 est de 11 million dollars.", quote)[0])

    def test_http_error_keeps_status_and_body(self):
        error = urllib.error.HTTPError("http://127.0.0.1:11434/api/chat", 400, "Bad Request", {},
                                       io.BytesIO(b'{"error":"schema not supported"}'))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as ctx:
                StructuredOllamaClient().ask_structured("s", "u")
        self.assertIn("400", str(ctx.exception))
        self.assertIn("schema not supported", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
