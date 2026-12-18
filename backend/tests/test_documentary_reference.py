"""Offline controls, including a synthetic non-WFC bank and exhibit."""
import csv
import hashlib
import json

import pytest

from documentary_reference import AnnualRegistry, GENERATED, HEADERS, check_documentary, strategy_pass
from rescore_documentary import PROTOCOL, publish, read_originals, rescore

BANK, YEAR = "ABC", 2021
ACC = "0000000123-22-000007"
PREFIX = "https://www.sec.gov/Archives/edgar/data/123/000000012322000007/"
QUOTE = "The bank manages credit risk."
BODY = QUOTE + " Its portfolio is monitored."


def _write_csv(file, row):
    with file.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)


def sample(root, *, kind="EX-13", exhibit_number="13", link="annual.htm", url=None, linked=True):
    folder = root / ".cache/sec_filings_catalogue"
    folder.mkdir(parents=True)
    data = root / "data"
    data.mkdir()
    main = "ABC_2021_000000012322000007.html"
    exhibit = "ABC_2021_exhibit13.html"
    primary = PREFIX + "main.htm"
    annual = url or PREFIX + "annual.htm"
    anchor = f'<a href="{link}">2021 Annual Report to Shareholders</a>'
    html = (f"<table><tr><td>{exhibit_number}</td><td>{anchor}</td></tr></table>" if linked else anchor)
    catalog = dict(ticker=BANK, fiscal_year=YEAR, period_end="2021-12-31", cik=123, status="found",
                   form="10-K", accession_number=ACC, document_url=primary)
    (data / "filings_all_2020_2025.json").write_text(json.dumps({"filings": [catalog]}), encoding="utf-8")

    def audit(name, text):
        raw = text.encode("utf-8")
        (folder / name).write_bytes(raw)
        return dict(local_path=name, ticker=BANK, sha256=hashlib.sha256(raw).hexdigest(),
                    size_bytes=len(raw), status="downloaded")

    parent = audit(main, f"<p>{BODY}</p>" + html)
    child = audit(exhibit, f"<p>{BODY}</p>")
    _write_csv(data / "download_audit_all_2020_2025.csv",
               dict(parent, fiscal_year=YEAR, accession_number=ACC, document_url=primary))
    _write_csv(data / "sec_document_quality_audit_2020_2025.csv",
               dict(ticker=BANK, year=YEAR, primary_exists=True, supplement_exists=True,
                    chosen_document="EXHIBIT_13", chosen_local_path=exhibit))
    _write_csv(data / "abc_exhibit13_audit_test.csv", dict(child, year=YEAR, exhibit_url=annual))
    registry = AnnualRegistry(root)
    audit_row = child if kind == "EX-13" else parent
    source = dict(source_id="S1", bank=BANK, year=YEAR, doc_type=kind, document=audit_row["local_path"],
                  official_url=annual if kind == "EX-13" else primary, sha256=audit_row["sha256"],
                  accession_number=ACC, excerpt=BODY)
    if kind == "10-K":
        source["excerpt"] = BODY + " 13 2021 Annual Report to Shareholders"
    row = dict(sources=[source], claims=[], protocol="stage54-v1", group="documentary", case=1,
               strategy="rag", status="documentary_retrieval", fallback=False, success=False,
               question="What does ABC report about credit risk in 2021?",
               answer=HEADERS["documentary_retrieval"] + "\n\n[SEC:S1] " + QUOTE)
    return registry, row


def checks(registry, row, topic="credit risk"):
    return check_documentary(row, BANK, YEAR, topic, registry)


@pytest.mark.parametrize("kind", ["10-K", "EX-13"])
def test_official(tmp_path, kind):
    registry, row = sample(tmp_path, kind=kind)
    result = rescore(row, registry)
    assert result["documentary_pass"] and result["success"] and not result["success_v1"]
    assert result["protocol"] == PROTOCOL and row["protocol"] == "stage54-v1"
    assert result["displayed_quotes_valid"] == result["citations_valid"] == 1


@pytest.mark.parametrize("field,bad,flag", [
    ("bank", "XYZ", "bank_match"), ("year", 2020, "year_match"),
    ("document", "other.html", "document_identity_match"),
    ("doc_type", "EX-99", "document_identity_match"),
    ("accession_number", "0000000123-22-000008", "accession_match"),
    ("sha256", "0" * 64, "sha256_match"),
    ("official_url", "https://example.org/annual.htm", "provenance_match"),
    ("excerpt", BODY + " Counterfeit.", "passage_authentic"),
])
def test_metadata_and_passage(tmp_path, field, bad, flag):
    registry, row = sample(tmp_path)
    row["sources"][0][field] = bad
    outcome = checks(registry, row)
    assert not outcome[flag] and not outcome["documentary_pass"]
    assert outcome["bank_period_match"] == (field not in ("bank", "year"))


@pytest.mark.parametrize("options", [
    {"exhibit_number": "99"}, {"link": "unrelated.htm"}, {"linked": False},
    {"url": "https://www.sec.gov/Archives/edgar/data/123/000000012322000008/annual.htm"},
])
def test_unproven_attachment(tmp_path, options):
    registry, row = sample(tmp_path, **options)
    assert not checks(registry, row)["documentary_pass"]


@pytest.mark.parametrize("name", ["ABC_2021_000000012322000007.html", "ABC_2021_exhibit13.html"])
def test_original_must_match_download_audit(tmp_path, name):
    registry, row = sample(tmp_path)
    path = registry.folder / name
    path.write_bytes(path.read_bytes().replace(b"bank", b"firm"))
    assert not checks(registry, row)["documentary_pass"]


@pytest.mark.parametrize("status", list(HEADERS))
def test_extract_and_fallback(tmp_path, status):
    registry, row = sample(tmp_path)
    fallback = status == "extractive_fallback"
    row.update(status=status, strategy="tools_reflection" if fallback else "rag", fallback=fallback,
               answer=HEADERS[status] + "\n\n[SEC:S1] " + QUOTE)
    valid = checks(registry, row)
    assert valid["documentary_pass"]
    assert strategy_pass(row, valid) == (not fallback)
    row["answer"] = row["answer"].replace("manages", "eliminates")
    invalid = checks(registry, row)
    assert invalid["citation_resolution"] and invalid["topic_match"]
    assert not invalid["displayed_quotes_authentic"] and not invalid["documentary_pass"]


@pytest.mark.parametrize("change", ["unknown", "duplicate", "missing", "topic", "extra"])
def test_reference_failures(tmp_path, change):
    registry, row = sample(tmp_path)
    if change == "unknown":
        row["answer"] = row["answer"].replace("S1", "S99")
    if change == "duplicate":
        row["sources"].append(dict(row["sources"][0]))
    if change == "missing":
        row["sources"] = []
    if change == "extra":
        row["answer"] += "\nUnsupported assertion"
    result = checks(registry, row, "market risk" if change == "topic" else "credit risk")
    assert not result["documentary_pass"]
    if change in ("unknown", "duplicate", "missing"):
        assert not result["citation_resolution"]


def test_generation_requires_verified_matching_claims(tmp_path):
    registry, row = sample(tmp_path)
    row.update(strategy="tools_reflection", status=GENERATED, verification={"passed": True},
               verified_citations=True, claims=[dict(source_id="S1", evidence_quote=QUOTE)],
               answer=f"Extrait SEC : « {QUOTE} » [SEC:S1]")
    assert rescore(row, registry)["success"]
    assert not rescore(dict(row, fallback=True), registry)["success"]
    assert not rescore(dict(row, verified_citations=False), registry)["success"]
    row["claims"][0]["evidence_quote"] = "Unsupported"
    assert not rescore(row, registry)["success"]


def test_frozen_input_and_exclusive_exports(tmp_path):
    (tmp_path / "benchmark-50.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        read_originals(tmp_path)
    publish(tmp_path, [{"protocol": PROTOCOL}])
    with pytest.raises(FileExistsError):
        publish(tmp_path, [])
    assert (tmp_path / "benchmark-50.json").read_text(encoding="utf-8") == "[]"
