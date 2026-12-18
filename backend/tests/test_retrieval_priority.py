"""Les termes financiers exacts priment sur des passages lexicalement voisins."""
import tempfile
import unittest
from pathlib import Path

from duomind_research.agents import PlannerAgent, RetrievalAgent
from duomind_research.indexer import connection
from duomind_research.grounded_pipeline import ResearchOrchestrator
from duomind_research.passages import ranked_spans


class RetrievalPriorityTests(unittest.TestCase):
    def test_passage_uses_verbatim_complete_relevant_sentence(self):
        excerpt = "iddle of a word. Credit risk is the risk of a borrower defaulting on a loan. Market risk is also monitored. Trailing frag"
        passage = ResearchOrchestrator._passage(excerpt, "credit risk")
        self.assertEqual(passage, "Credit risk is the risk of a borrower defaulting on a loan.")
        self.assertIn(passage, excerpt)

    def test_passage_does_not_make_up_missing_sentence(self):
        excerpt = "credit risk is mentioned but this chunk ends mid sen"
        self.assertIn("Aucune phrase complète", ResearchOrchestrator._passage(excerpt, "credit risk"))

    def test_risk_quote_requires_complete_original_sentence(self):
        source = "runcated start. Credit risk can cause losses. trailing fragment"
        locate = ResearchOrchestrator._citation_span
        terms = ("credit risk",)
        span = locate("Credit risk can cause losses.", source, terms)
        self.assertEqual(source[slice(*span)], "Credit risk can cause losses.")
        self.assertIsNone(locate("runcated start.", source, terms))
        self.assertIsNone(locate("Credit risk can cause", source, terms))
        self.assertIsNone(locate("Credit risk causes losses.", source, terms))

    def test_passage_does_not_stop_at_decimals_or_abbreviations(self):
        quote = "Wells Fargo net income for 2024 was $19.7 billion ($5.37 diluted EPS) in the U.S. market."
        source = "End of the previous indexed sentence. " + quote + " Truncated fragment"
        self.assertEqual(ResearchOrchestrator._passage(source, "financial performance"), quote)
        self.assertIsNone(ResearchOrchestrator._citation_span("Wells Fargo net income for 2024 was $19.", source, ()))

    def test_ranked_passages_exclude_cross_references_and_incomplete_text(self):
        quote = "Market risk limits are monitored using stress tests and sensitivity measures."
        source = "Partial fragment. See Market Risk Management on page 74. " + quote + " Market risk might influence"
        ranked, = ranked_spans(source, ("market risk",), risk=True)
        self.assertEqual(source[ranked.start:ranked.end], quote)
    def test_risk_phrase_prioritized_and_bank_year_filter_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'index.sqlite3'
            con = connection(db)
            with con:
                for bank, year, text in (
                    ('JPM', 2025, 'Credit ratings and other financial risk issues.'),
                    ('JPM', 2025, 'Credit risk is evaluated using documented procedures.'),
                    ('BAC', 2025, 'Credit risk belongs to another company.'),
                    ('JPM', 2024, 'Credit risk belongs to another year.'),
                ):
                    con.execute('INSERT OR IGNORE INTO filings(bank,year,basename,file_sha256,doc_type,chunk_count) VALUES(?,?,?,?,?,?)',
                                (bank, year, 'synthetic.html', '0' * 64, 'TEST', 1))
                    filing_id = con.execute('SELECT id FROM filings WHERE bank=? AND year=?', (bank, year)).fetchone()[0]
                    ordinal = con.execute('SELECT count(*) FROM chunks WHERE filing_id=?', (filing_id,)).fetchone()[0]
                    con.execute('INSERT INTO chunks(filing_id,ordinal,body) VALUES(?,?,?)', (filing_id, ordinal, text))
            con.close()
            question = 'What is the credit risk?'
            found = RetrievalAgent().retrieve(db, question, PlannerAgent().plan(question, 'JPM', 2025))
            self.assertIn('Credit risk is evaluated', found[0].excerpt)
            self.assertTrue(all((item.bank, item.year) == ('JPM', 2025) for item in found))
            self.assertTrue(all('credit risk' in item.excerpt.lower() for item in found))

    def test_general_risk_does_not_use_benefits_or_other_bank(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'index.sqlite3'
            con = connection(db)
            with con:
                for bank, text in (('JPM', 'Benefits and wellness packages support employees and families.'),
                                   ('JPM', 'Credit Risk 12 Market Risk 13 Liquidity Risk 14 Operational Risk 15'),
                                   ('JPM', 'Credit risk is managed through limits.'),
                                   ('BAC', 'Market risk is monitored by management.')):
                    con.execute('INSERT OR IGNORE INTO filings(bank,year,basename,file_sha256,doc_type,chunk_count) VALUES(?,?,?,?,?,?)',
                                (bank, 2025, 'synthetic.html', '0' * 64, 'TEST', 1))
                    filing_id = con.execute('SELECT id FROM filings WHERE bank=?', (bank,)).fetchone()[0]
                    ordinal = con.execute('SELECT count(*) FROM chunks WHERE filing_id=?', (filing_id,)).fetchone()[0]
                    con.execute('INSERT INTO chunks(filing_id,ordinal,body) VALUES(?,?,?)', (filing_id, ordinal, text))
            con.close()
            found = RetrievalAgent().retrieve(db, 'risk factors', {'bank': 'JPM', 'year': 2025})
            self.assertEqual(len(found), 1)
            self.assertIn('Credit risk', found[0].excerpt)
            self.assertEqual(found[0].bank, 'JPM')


if __name__ == '__main__':
    unittest.main()
