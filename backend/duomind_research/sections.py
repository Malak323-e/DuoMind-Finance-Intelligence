"""Conservative 10-Q sections, checked on demand against the indexed HTML hash."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from lxml import etree, html

from .indexer import MAX_FILE_BYTES

# Require the immediately subsequent regulatory Item, not just a matching title.
BOUNDS = {
    "risk_factors": ("Risk Factors", "Unregistered Sales of Equity Securities and Use of Proceeds"),
    "market_disclosures": ("Quantitative and Qualitative Disclosures About Market Risk", "Controls and Procedures"),
}


def _plain(text: str) -> str:
    return " ".join(text.split()).strip(" .").casefold()


def _title(text: str) -> str:
    return re.sub(r"^item \d+[a-z]?[.:]?\s+", "", _plain(text))


def verified_section(folder: Path, basename: str, digest: str, section: str) -> tuple[str, str] | None:
    path = folder / basename
    if (Path(basename).name != basename or not path.is_file() or path.is_symlink()
            or path.resolve().parent != folder.resolve() or path.stat().st_size > MAX_FILE_BYTES):
        return None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        return None
    tree = html.fromstring(raw, parser=html.HTMLParser(no_network=True))
    labels = BOUNDS[section]
    targets = [set(), set()]
    for link in tree.xpath('//a[starts-with(@href,"#")]'):
        label = _title(link.text_content())
        for i, expected in enumerate(labels):
            if label == expected.casefold():
                targets[i].add(link.get("href")[1:])
    if any(len(ids) != 1 for ids in targets) or targets[0] == targets[1]:
        return None
    first, last = (next(iter(ids)) for ids in targets)
    nodes = [tree.xpath('//*[@id=$key or @name=$key]', key=key) for key in (first, last)]
    if any(len(result) != 1 for result in nodes):
        return None
    start, end = (result[0] for result in nodes)
    # Collect visible text in DOM order, including tails, stopping exactly at the
    # next target. Check *both* destination headings (some filings reuse IDs).
    windows = [[], []]
    active = -1
    walk = etree.iterwalk(tree, events=("start", "end"))
    for event, node in walk:
        if event == "start":
            if node is end:
                if active != 0:
                    return None
                active = 1
            elif node is start:
                active = 0
            if node.tag in {"ix:header", "script", "style", "noscript", "svg"}:
                walk.skip_subtree()
                continue
        if active >= 0:
            s = node.text if event == "start" else node.tail
            if s and s.strip():
                windows[active].append(s.strip())
                if active == 1 and len(windows[1]) >= 12:
                    break
    parts = [" ".join(" ".join(w).split()) for w in windows]
    for expected, actual in zip(labels, parts):
        heading = re.sub(r"^table of contents\s+", "", _plain(actual))
        if not re.match(re.escape(expected.casefold()) + r"\b", _title(heading)):
            return None
    return first, parts[0]


def section_intersection(chunk: str, section_text: str) -> str | None:
    """Withhold partial boundary chunks unless the whole section fits inside."""
    if section_text in chunk:
        return section_text
    if chunk in section_text:
        return chunk
    return None
