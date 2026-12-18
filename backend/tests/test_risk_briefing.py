from duomind_research.router import _documentary_summary


def test_risk_briefing_only_uses_checked_scoped_quotes():
    quote = "Market risk exposures are subject to monitoring position limits and daily reviews."
    source = {"source_id":"S1","bank":"BAC","year":2024,"sha256":"a"*64,"document":"report.htm",
              "official_url":"https://www.sec.gov/Archives/report.htm","excerpt":quote}
    data = {"status":"generated_grounded_checks_passed","verification":{"passed":True},
            "sources":[source],"claims":[{"source_id":"S1","evidence_quote":quote},
                                        {"source_id":"S1","evidence_quote":"Unsupported losses."}]}
    summary = _documentary_summary(data,"BAC",2024,"market risk")
    assert summary["mode"] == "ollama_selection"
    paragraphs = summary["narrative"]["fr"]
    assert "surveillance des limites de position" in " ".join(p["text"] for p in paragraphs)
    assert [p["quote"] for p in paragraphs if "quote" in p] == [quote]
    assert all("Unsupported" not in p["text"] and "Conséquences" not in p["text"] for p in paragraphs)
    assert not _documentary_summary(data,"JPM",2024,"market risk")["excerpts"]
