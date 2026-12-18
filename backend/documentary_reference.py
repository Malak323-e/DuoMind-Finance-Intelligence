"""Independent stage54-v2 documentary checks. No SQLite, model or assistant calls."""
import csv
import gc
import hashlib
import json
import re
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin

from bs4 import XMLParsedAsHTMLWarning
from lxml import html

# Pure text/fragment functions only. Never trust index metadata or the stored body.
from duomind_research.indexer import chunks, visible_text


@dataclass(frozen=True)
class Document:
    kind: str
    name: str
    accession: str
    url: str
    digest: str
    passages: frozenset[str]


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _one(rows, bank, year, field="year"):
    matches = [r for r in rows if r["ticker"] == bank and str(r[field]) == str(year)]
    return matches[0] if len(matches) == 1 else None


def _name(value):
    return value.replace("\\", "/").split("/")[-1]


def _sec_url(url, prefix):
    return url.startswith(prefix) and bool(re.fullmatch(r"[\w-]+(?:\.[\w-]+)*\.html?", url[len(prefix):], re.ASCII))


def _linked_exhibit(raw, parent_url, exhibit_url, year):
    # Require an actual exhibit-index row, not just any mention of the filename.
    tree = html.fromstring(raw, parser=html.HTMLParser(no_network=True))
    for anchor in tree.xpath("//tr//a[@href]"):
        if urljoin(parent_url, anchor.get("href")) != exhibit_url:
            continue
        row = anchor.xpath("ancestor::tr[1]")[0]
        cells = [" ".join(td.text_content().split()) for td in row.xpath("./td | ./th")]
        first = next((cell for cell in cells if cell), "")
        if (re.fullmatch(r"(?:Exhibit\s+)?13(?:\.0+)?\.?", first, re.I)
                and re.search(r"\bannual report\b", " ".join(cells), re.I)
                and re.search(rf"\b{year}\b", " ".join(cells))):
            return True
    return False


def _fragments(raw):
    # Use the identical visible-text convention for iXBRL and for the index.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        text = visible_text(raw)
    gc.collect()  # release the parsed HTML tree before the next annual report
    return frozenset(body for _, body in chunks(text))


class AnnualRegistry:
    def __init__(self, root=Path(__file__).resolve().parent):
        data = root / "data"
        self.folder = root / ".cache/sec_filings_catalogue"
        self.catalogue = json.loads((data / "filings_all_2020_2025.json").read_text("utf-8-sig"))["filings"]
        self.downloads = _csv(data / "download_audit_all_2020_2025.csv")
        self.quality = _csv(data / "sec_document_quality_audit_2020_2025.csv")
        self.exhibits = [row for path in data.glob("*exhibit13_audit_*.csv") for row in _csv(path)]
        self.resolve = lru_cache(maxsize=48)(self._resolve)

    def _verified_file(self, audit, name):
        path = self.folder / name
        if (not audit or audit["status"] not in {"downloaded", "cached"}
                or _name(audit["local_path"]) != name or path.is_symlink() or not path.is_file()
                or path.resolve().parent != self.folder.resolve()
                or str(path.stat().st_size) != audit["size_bytes"]):
            return None
        raw = path.read_bytes()
        return raw if hashlib.sha256(raw).hexdigest() == audit["sha256"] else None

    def _resolve(self, bank, year, kind):
        if not re.fullmatch("[A-Z]{1,6}", bank) or kind not in {"10-K", "EX-13"}:
            return None
        record = _one(self.catalogue, bank, year, "fiscal_year")
        audit = _one(self.downloads, bank, year, "fiscal_year")
        quality = _one(self.quality, bank, year)
        if (not record or not audit or not quality or record["status"] != "found"
                or record["form"] != "10-K" or not record["period_end"].startswith(f"{year}-")
                or quality["primary_exists"] != "True"):
            return None
        acc = record["accession_number"]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            return None
        compact = acc.replace("-", "")
        prefix = f"https://www.sec.gov/Archives/edgar/data/{int(record['cik'])}/{compact}/"
        url = record["document_url"]
        name = f"{bank}_{year}_{compact}.html"
        if not _sec_url(url, prefix) or audit["accession_number"] != acc or audit["document_url"] != url:
            return None
        raw = self._verified_file(audit, name)
        if not raw:
            return None
        if kind == "EX-13":
            audit = _one(self.exhibits, bank, year)
            name = f"{bank}_{year}_exhibit13.html"
            if (not audit or quality["supplement_exists"] != "True"
                    or quality["chosen_document"] != "EXHIBIT_13"
                    or _name(quality["chosen_local_path"]) != name):
                return None
            link = audit["exhibit_url"]
            if (not _sec_url(link, prefix) or link == url
                    or not _linked_exhibit(raw, url, link, year)):
                return None
            raw = self._verified_file(audit, name)
            if not raw:
                return None
            url = link
        return Document(kind, name, acc, url, audit["sha256"], _fragments(raw))


GENERATED = "generated_grounded_checks_passed"
HEADERS = {
    "documentary_retrieval": "Passages documentaires récupérés, à examiner dans leur contexte :",
    "extractive_fallback": ("Les affirmations générées n'ont pas passé tous les contrôles. "
                            "Extraits SEC à consulter, sans synthèse financière vérifiée :"),
}
REFERENCE = re.compile(r"\[SEC:([^\]]+)\]")


def _displayed(result):
    """Parse all v1 quote lines. Unexpected formats fail closed."""
    lines = [line.strip() for line in result["answer"].splitlines() if line.strip()]
    if result["status"] in HEADERS:
        if not lines or lines.pop(0) != HEADERS[result["status"]]:
            return []
        pattern = r"\[SEC:(S\d+)\] (.+)"
    elif result["status"] == GENERATED:
        pattern = r"Extrait SEC : « (.+) » \[SEC:(S\d+)\]"
    else:
        return []
    pairs = []
    for line in lines:
        match = re.fullmatch(pattern, line)
        if not match:
            return []
        a, b = match.groups()
        pairs.append((b, a) if result["status"] == GENERATED else (a, b))
    return pairs


def check_documentary(result, bank, year, topic, registry):
    sources = result["sources"]
    ids = [s["source_id"] for s in sources]
    unique = len(ids) == len(set(ids)) and all(re.fullmatch(r"S\d+", x) for x in ids)
    by_id = dict(zip(ids, sources)) if unique else {}
    references = REFERENCE.findall(result["answer"])
    pairs = _displayed(result)
    details = []
    for s in sources:
        doc = registry.resolve(bank, year, s["doc_type"])
        details.append({
            "bank_match": s["bank"] == bank,
            "year_match": s["year"] == year,
            "document_identity_match": doc is not None and s["document"] == doc.name,
            "accession_match": doc is not None and s["accession_number"] == doc.accession,
            "sha256_match": doc is not None and s["sha256"] == doc.digest,
            "provenance_match": doc is not None and s["official_url"] == doc.url,
            "passage_authentic": doc is not None and s["excerpt"] in doc.passages,
        })
    controls = ("bank_match", "year_match", "document_identity_match", "accession_match",
                "sha256_match", "provenance_match", "passage_authentic")
    flags = {key: bool(details) and all(d[key] for d in details) for key in controls}
    accepted = {ref for ref, d in zip(ids, details) if unique and all(d.values())}
    original = {ref for ref, d in zip(ids, details) if unique and d["passage_authentic"]}
    resolved = sum(ref in by_id for ref in references)
    # Keep lexical matching on the cited passages separate from provenance.
    hits = sum(topic.casefold() in by_id[ref]["excerpt"].casefold() for ref in set(references) & by_id.keys())
    exact = sum(ref in original and bool(quote.strip()) and quote in by_id[ref]["excerpt"]
                for ref, quote in pairs)
    authentic = bool(references) and [ref for ref, _ in pairs] == references and exact == len(references)
    claims = [(c["source_id"], c["evidence_quote"]) for c in result.get("claims", [])]
    unmatched = sum(ref not in original or not quote or quote not in by_id[ref]["excerpt"]
                    for ref, quote in claims)
    aligned = claims == pairs if result["status"] == GENERATED else not claims
    return {
        **flags, "bank_period_match": bool(sources) and flags["bank_match"] and flags["year_match"],
        "passages": len(sources), "source_ids_unique": unique,
        "citations": len(references), "resolved_references": resolved,
        "citation_resolution": bool(references) and resolved == len(references),
        "citations_valid": sum(ref in accepted for ref in references),
        "topic_hits": hits, "topic_match": hits > 0,
        "displayed_quotes_valid": exact, "displayed_quotes_authentic": authentic,
        "unmatched_quotes": unmatched, "claims_aligned": aligned,
        "documentary_pass": bool(sources) and all(flags.values()) and authentic
                            and hits > 0 and not unmatched and aligned,
    }


def strategy_pass(row, checks):
    if row["strategy"] == "llm_only":
        return None
    if not checks["documentary_pass"] or row["fallback"]:
        return False
    if row["strategy"] == "rag":
        return row["status"] == "documentary_retrieval"
    return (row["strategy"] in {"tools_once", "tools_reflection"} and row["status"] == GENERATED
            and row["verification"]["passed"] is True and row["verified_citations"] is True
            and bool(row["claims"]))
