"""Complement an absent URL only when local HTML, catalogue, audit and index agree."""
from functools import lru_cache
from pathlib import Path

@lru_cache(maxsize=8)
def verified_url(root: Path, bank, year, accession, basename, digest):
    if not basename.endswith("_exhibit13.html"):
        return None
    from documentary_reference import AnnualRegistry
    try:
        doc = AnnualRegistry(root).resolve(bank, year, "EX-13")
    except (OSError, ValueError, KeyError):
        return None
    if doc and (doc.name, doc.accession, doc.digest) == (basename, accession, digest):
        return doc.url
    return None
