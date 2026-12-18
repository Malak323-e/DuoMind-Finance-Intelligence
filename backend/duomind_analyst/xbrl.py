"""Extraction exacte de faits depuis un rapport SEC en XBRL en ligne (iXBRL).

Pourquoi : un tableau SEC aplati en texte perd les colonnes ; l'iXBRL, lui, porte pour
chaque chiffre son concept, sa période, son unité, ses dimensions et son identifiant.
Aucune interprétation par un LLM : lecture déterministe, échec explicite si ambigu.

Module en lecture seule : ne télécharge rien, n'écrit que le cache optionnel demandé.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable

from lxml import etree

NS_IX = "http://www.xbrl.org/2013/inlineXBRL"
NS_XBRLI = "http://www.xbrl.org/2003/instance"
NS_XBRLDI = "http://xbrl.org/2006/xbrldi"
_IX = "{%s}" % NS_IX
_XB = "{%s}" % NS_XBRLI
_DI = "{%s}" % NS_XBRLDI
CACHE_VERSION = 1


@dataclass(frozen=True)
class Period:
    start: str | None   # None pour une valeur instantanée (bilan)
    end: str            # date de fin ou date de l'instant

    @property
    def is_instant(self) -> bool:
        return self.start is None

    @property
    def days(self) -> int | None:
        if self.start is None:
            return None
        return (date.fromisoformat(self.end) - date.fromisoformat(self.start)).days

    @property
    def kind(self) -> str:
        """instant | annual | quarter | ytd | other (d'après la durée)."""
        d = self.days
        if d is None:
            return "instant"
        if 350 <= d <= 380:
            return "annual"
        if 80 <= d <= 100:
            return "quarter"
        if 170 <= d <= 280:
            return "ytd"      # cumul 6 ou 9 mois (10-Q)
        return "other"


@dataclass(frozen=True)
class Fact:
    concept: str                  # ex. "us-gaap:InterestIncomeExpenseNet"
    value: Decimal                # valeur réelle (échelle et signe appliqués)
    unit: str                     # ex. "iso4217:USD", "xbrli:pure", "iso4217:USD/xbrli:shares"
    period: Period
    dims: tuple[tuple[str, str], ...]   # () = fait consolidé sans dimension
    decimals: str | None
    fact_id: str | None
    context_id: str
    raw_text: str
    scale: int
    occurrences: int = 1          # nombre d'affichages identiques dans le document


@dataclass
class FilingMeta:
    path: str
    sha256: str
    registrant: str | None = None
    doc_type: str | None = None
    period_end: str | None = None
    fiscal_year_focus: str | None = None
    fiscal_period_focus: str | None = None
    cik: str | None = None
    ticker: str | None = None


@dataclass
class FactStore:
    meta: FilingMeta
    facts: list[Fact] = field(default_factory=list)
    conflicts: dict[tuple, list[str]] = field(default_factory=dict)  # clé -> valeurs divergentes
    skipped: int = 0              # faits illisibles écartés (format non pris en charge)
    _index: dict[str, list[Fact]] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self._reindex()

    def _reindex(self):
        self._index = {}
        for fact in self.facts:
            self._index.setdefault(fact.concept, []).append(fact)

    def concepts(self) -> set[str]:
        return set(self._index)

    def find(self, concept: str, *, end: str | None = None, kind: str | None = None,
             dims: tuple = (), unit_prefix: str | None = None) -> list[Fact]:
        """Faits d'un concept, filtrés. dims=() impose le niveau consolidé."""
        out = []
        for fact in self._index.get(concept, ()):
            if fact.dims != dims:
                continue
            if end is not None and fact.period.end != end:
                continue
            if kind is not None and fact.period.kind != kind:
                continue
            if unit_prefix is not None and not fact.unit.startswith(unit_prefix):
                continue
            out.append(fact)
        return out

    def conflict(self, concept: str, end: str, dims: tuple = ()) -> bool:
        return any(k[0] == concept and k[2] == end and k[4] == dims for k in self.conflicts)


# --------------------------------------------------------------------------- lecture

_NUM_DOT = re.compile(r"^[+-]?\d{1,3}(?:[,\s\u00a0]\d{3})*(?:\.\d+)?$|^[+-]?\d+(?:\.\d+)?$")
_NUM_COMMA = re.compile(r"^[+-]?\d{1,3}(?:[.\s\u00a0]\d{3})*(?:,\d+)?$|^[+-]?\d+(?:,\d+)?$")
_ZERO_FORMATS = {"fixed-zero", "zerodash", "fixedzero"}


def _parse_number(text: str, fmt: str | None) -> Decimal | None:
    raw = text.strip().replace("\u00a0", " ")
    name = (fmt or "").split(":")[-1]
    if name in _ZERO_FORMATS:
        return Decimal(0)
    if name in ("numwordsen",):
        return Decimal(0) if raw.lower() in ("no", "none", "nil") else None
    try:
        if name in ("num-comma-decimal", "numcommadecimal"):
            if not _NUM_COMMA.match(raw):
                return None
            return Decimal(re.sub(r"[.\s]", "", raw).replace(",", "."))
        if name in ("", "num-dot-decimal", "numdotdecimal"):
            if raw in ("", "-", "—", "–"):
                return Decimal(0) if name else None
            if not _NUM_DOT.match(raw):
                return None
            return Decimal(re.sub(r"[,\s]", "", raw))
    except InvalidOperation:
        return None
    return None   # format inconnu : on n'invente rien


def _contexts(root) -> dict[str, tuple[Period, tuple]]:
    result = {}
    for ctx in root.iter(_XB + "context"):
        cid = ctx.get("id")
        period = ctx.find(_XB + "period")
        if cid is None or period is None:
            continue
        instant = period.findtext(_XB + "instant")
        start = period.findtext(_XB + "startDate")
        end = period.findtext(_XB + "endDate")
        try:
            if instant:
                p = Period(None, instant.strip())
            elif start and end:
                p = Period(start.strip(), end.strip())
            else:
                continue
            date.fromisoformat(p.end)
        except ValueError:
            continue
        dims = []
        for member in ctx.iter(_DI + "explicitMember", _DI + "typedMember"):
            dims.append((member.get("dimension", "?"), "".join(member.itertext()).strip()))
        result[cid] = (p, tuple(sorted(dims)))
    return result


def _units(root) -> dict[str, str]:
    result = {}
    for unit in root.iter(_XB + "unit"):
        uid = unit.get("id")
        if uid is None:
            continue
        divide = unit.find(_XB + "divide")
        if divide is not None:
            num = [m.text.strip() for m in divide.find(_XB + "unitNumerator").iter(_XB + "measure")]
            den = [m.text.strip() for m in divide.find(_XB + "unitDenominator").iter(_XB + "measure")]
            result[uid] = "/".join(num) + "/" + "/".join(den)
        else:
            result[uid] = "*".join(m.text.strip() for m in unit.iter(_XB + "measure"))
    return result


def _dei(root) -> dict[str, str]:
    wanted = {"dei:EntityRegistrantName", "dei:DocumentType", "dei:DocumentPeriodEndDate",
              "dei:DocumentFiscalYearFocus", "dei:DocumentFiscalPeriodFocus",
              "dei:EntityCentralIndexKey", "dei:TradingSymbol"}
    found: dict[str, str] = {}
    for el in root.iter(_IX + "nonNumeric"):
        name = el.get("name")
        if name in wanted and name not in found:
            found[name] = " ".join("".join(el.itertext()).split())
    return found


def _iso_date(text: str | None) -> str | None:
    if not text:
        return None
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return __import__("datetime").datetime.strptime(text.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()



def _precision(decimals: str | None) -> float:
    """Plus grand = plus précis. 'INF' (ou absent) = exact."""
    if decimals is None or decimals.upper() == "INF":
        return float("inf")
    try:
        return float(int(decimals))
    except ValueError:
        return float("-inf")


def _resolve(values: list[Decimal], decs: list[str | None]) -> tuple[Decimal, str | None] | None:
    """Un même fait peut apparaître arrondi (« 5,3 Md$ » en texte) et exact (« 5 309 M$ » en
    tableau). C'est cohérent si la valeur arrondie est à une demi-unité de la valeur précise :
    on garde la plus précise. Sinon c'est un vrai conflit et le fait est écarté."""
    pairs = list(zip(values, decs))
    best_value, best_dec = max(pairs, key=lambda p: _precision(p[1]))
    for value, dec in pairs:
        if value == best_value:
            continue
        prec = _precision(dec)
        if prec in (float("inf"), float("-inf")):
            return None
        if abs(best_value - value) > Decimal(5) * (Decimal(10) ** (-int(prec) - 1)):
            return None
    return best_value, best_dec


def parse_ixbrl(path: Path) -> FactStore:
    """Parse un document iXBRL. Lève ValueError si ce n'est pas de l'iXBRL exploitable."""
    parser = etree.XMLParser(huge_tree=True, recover=True, resolve_entities=False, no_network=True)
    root = etree.parse(str(path), parser).getroot()
    if root is None:
        raise ValueError(f"Document illisible : {path.name}")
    contexts, units = _contexts(root), _units(root)
    if not contexts:
        raise ValueError(f"Aucun contexte XBRL dans {path.name} (pas un iXBRL ?)")
    dei = _dei(root)
    meta = FilingMeta(
        path=path.name, sha256=sha256_file(path),
        registrant=dei.get("dei:EntityRegistrantName"), doc_type=dei.get("dei:DocumentType"),
        period_end=_iso_date(dei.get("dei:DocumentPeriodEndDate")),
        fiscal_year_focus=dei.get("dei:DocumentFiscalYearFocus"),
        fiscal_period_focus=dei.get("dei:DocumentFiscalPeriodFocus"),
        cik=dei.get("dei:EntityCentralIndexKey"), ticker=dei.get("dei:TradingSymbol"))

    merged: dict[tuple, dict] = {}
    skipped = 0
    for el in root.iter(_IX + "nonFraction"):
        # Un nonFraction imbriqué est un doublon d'affichage : seul le plus externe compte.
        if any(a.tag == _IX + "nonFraction" for a in el.iterancestors()):
            continue
        name, cref, uref = el.get("name"), el.get("contextRef"), el.get("unitRef")
        ctx = contexts.get(cref or "")
        if not name or ctx is None or uref not in units:
            skipped += 1
            continue
        if el.get(f"{{http://www.w3.org/2001/XMLSchema-instance}}nil") == "true":
            continue
        text = "".join(el.itertext())
        value = _parse_number(text, el.get("format"))
        if value is None:
            skipped += 1
            continue
        try:
            scale = int(el.get("scale") or 0)
        except ValueError:
            skipped += 1
            continue
        value = value * (Decimal(10) ** scale)
        if el.get("sign") == "-":
            value = -value
        period, dims = ctx
        key = (name, cref, period.end, units[uref], dims, period.start)
        slot = merged.setdefault(key, {"values": [], "decs": [], "ids": [], "text": text.strip(),
                                       "decimals": el.get("decimals"), "scale": scale,
                                       "period": period, "unit": units[uref], "dims": dims})
        slot["values"].append(value)
        slot["decs"].append(el.get("decimals"))
        slot["ids"].append(el.get("id"))

    facts, conflicts = [], {}
    for key, slot in merged.items():
        chosen = _resolve(slot["values"], slot["decs"])
        if chosen is None:
            conflicts[key] = sorted({str(v) for v in slot["values"]})   # jamais choisi en silence
            continue
        value, decimals = chosen
        facts.append(Fact(concept=key[0], value=value, unit=slot["unit"],
                          period=slot["period"], dims=slot["dims"], decimals=decimals,
                          fact_id=next((i for i in slot["ids"] if i), None), context_id=key[1],
                          raw_text=slot["text"], scale=slot["scale"], occurrences=len(slot["values"])))
    return FactStore(meta=meta, facts=facts, conflicts=conflicts, skipped=skipped)


# --------------------------------------------------------------------------- cache

def _to_json(store: FactStore) -> dict:
    return {
        "v": CACHE_VERSION, "meta": store.meta.__dict__, "skipped": store.skipped,
        "conflicts": [[list(map(lambda x: x if not isinstance(x, tuple) else [list(p) for p in x], k)), v]
                      for k, v in store.conflicts.items()],
        "facts": [[f.concept, str(f.value), f.unit, f.period.start, f.period.end,
                   [list(d) for d in f.dims], f.decimals, f.fact_id, f.context_id,
                   f.raw_text, f.scale, f.occurrences] for f in store.facts],
    }


def _from_json(obj: dict) -> FactStore:
    facts = [Fact(concept=r[0], value=Decimal(r[1]), unit=r[2], period=Period(r[3], r[4]),
                  dims=tuple(tuple(d) for d in r[5]), decimals=r[6], fact_id=r[7], context_id=r[8],
                  raw_text=r[9], scale=r[10], occurrences=r[11]) for r in obj["facts"]]
    conflicts = {}
    for key, values in obj.get("conflicts", []):
        name, cref, end, unit, dims, start = key
        conflicts[(name, cref, end, unit, tuple(tuple(d) for d in dims), start)] = values
    return FactStore(meta=FilingMeta(**obj["meta"]), facts=facts, conflicts=conflicts,
                     skipped=obj.get("skipped", 0))


def load_store(path: Path, cache_dir: Path | None = None) -> FactStore:
    """Charge les faits d'un rapport ; cache gzip invalidé si le SHA-256 du rapport change."""
    if cache_dir is None:
        return parse_ixbrl(path)
    digest = sha256_file(path)
    cache_file = cache_dir / f"{path.stem}.{digest[:16]}.v{CACHE_VERSION}.json.gz"
    if cache_file.is_file():
        try:
            with gzip.open(cache_file, "rt", encoding="utf-8") as fh:
                return _from_json(json.load(fh))
        except (OSError, ValueError, KeyError, TypeError):
            pass   # cache corrompu : on reparse
    store = parse_ixbrl(path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(_to_json(store), fh, ensure_ascii=False)
    tmp.replace(cache_file)
    for old in cache_dir.glob(f"{path.stem}.*.json.gz"):
        if old != cache_file:
            old.unlink(missing_ok=True)
    return store


def looks_like_ixbrl(path: Path) -> bool:
    """Test rapide (sans parser) : le document contient-il des contextes ET des faits iXBRL ?

    La seule déclaration de l'espace de noms ne suffit pas : certains rapports la portent sans balisage."""
    import mmap
    try:
        with path.open("rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            return mm.find(b"<xbrli:context") != -1 and mm.find(b"<ix:nonFraction") != -1
    except (OSError, ValueError):
        return False
