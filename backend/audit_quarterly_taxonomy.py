"""Inspect local 2025 10-K inline XBRL names; candidates are not equivalence claims."""
from __future__ import annotations

import json
import re
from pathlib import Path

from quarterly import CONCEPTS

CACHE = Path(__file__).resolve().parent / ".cache" / "sec_filings_catalogue"
BANKS = ("JPM", "BAC", "WFC", "C", "GS", "MS")
FACT = re.compile(r"<ix:nonfraction\b[^>]*\bname\s*=\s*[\"']([^\"']+)", re.I)
INTEREST = re.compile(r"loan|lease|interest|capitalratio|netinterestmargin", re.I)


def inventory() -> dict:
    result = {}
    for bank in BANKS:
        paths = sorted(p for p in CACHE.glob(f"{bank}_2025_*.html") if "exhibit" not in p.name.lower())
        if not paths:
            result[bank] = {"status": "local_10k_missing"}
            continue
        text = paths[0].read_text(encoding="utf-8", errors="replace")
        names = set(FACT.findall(text))
        if not names:
            result[bank] = {"status": "no_inline_numerical_facts_found", "document": paths[0].name,
                            "note": "Inspect associated exhibits and filing structure; this is not evidence that concepts are absent."}
            continue
        selected = {metric: f"us-gaap:{tag}" in names for metric, tag in CONCEPTS.items()}
        extensions = sorted(name for name in names if not name.lower().startswith(("us-gaap:", "dei:", "srt:")) and INTEREST.search(name))
        result[bank] = {"status": "inspected_names_only", "document": paths[0].name,
                        "configured_concepts_present": selected, "candidate_extension_names": extensions}
    return result


if __name__ == "__main__":
    print(json.dumps(inventory(), ensure_ascii=False, indent=2))
