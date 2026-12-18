"""Sources de faits : iXBRL local (10-K), SEC companyfacts (10-K/10-Q), ratios DuoMind existants.

Chaque valeur renvoyée porte sa provenance complète. Rien n'est jamais estimé :
si un fait est absent, ambigu ou conflictuel, on renvoie une raison explicite.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import time
from corpus_mode import frozen
from collections import Counter
import importlib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from .catalog import METRICS, Metric
from .xbrl import FactStore, load_store


@dataclass(frozen=True)
class _Filing:
    bank: str
    year: int
    path: Path
    accession: str | None
    source_url: str | None
    doc_type: str


class Unavailable(Exception):
    """Fait non disponible : `code` stable (testable), `detail` lisible."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass
class FactResult:
    metric: str
    ticker: str
    period: str                  # "FY2025" | "Q2 2025"
    value: Decimal
    unit: str
    period_start: str | None
    period_end: str
    method: str                  # reported_xbrl | reported_companyfacts | derived_q4 | reference_dataset | derived
    source: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    confidence: str = "reported"  # reported | cross_checked | review_pending | derived


def _prior_year_end(end: str) -> str:
    d = date.fromisoformat(end)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:  # 29 février
        return d.replace(year=d.year - 1, day=28).isoformat()


# ----------------------------------------------------------------------------- iXBRL local

class LocalXbrlSource:
    """10-K annuels lus dans le cache SEC local (iXBRL), sélection de document réutilisée du RAG."""

    def __init__(self, backend_root: Path, cache_dir: Path | None = None):
        self.root = Path(backend_root)
        self.cache_dir = cache_dir
        self._stores: dict[tuple[str, int], tuple[FactStore, dict]] = {}
        self._filings: dict[tuple[str, int], object] = {}

    # -- découverte -----------------------------------------------------------
    def _filing(self, ticker: str, fy: int):
        key = (ticker, fy)
        if key not in self._filings:
            found = None
            try:   # sélection auditée du RAG si disponible (même document que l'index)
                from duomind_research.indexer import discover
                found = discover(self.root, ticker, fy)
            except ImportError:
                found = self._discover_fallback(ticker, fy)
            except Exception as exc:  # noqa: BLE001 - cache absent, année hors périmètre...
                raise Unavailable("NO_LOCAL_FILING", f"Dépôt local indisponible pour {ticker} FY{fy}") from exc
            if not found:
                raise Unavailable("NO_LOCAL_FILING", f"Aucun rapport local pour {ticker} FY{fy}")
            self._filings[key] = found[0]
        return self._filings[key]

    def _discover_fallback(self, ticker: str, fy: int) -> list:
        """Même règle que le RAG : EX-13 préféré pour WFC, sinon le 10-K principal."""
        folder = self.root / ".cache" / "sec_filings_catalogue"
        files = sorted(p for p in folder.glob(f"{ticker}_{fy}_*.html") if p.is_file() and not p.is_symlink())
        if not files:
            return []
        exhibit = [p for p in files if "exhibit13" in p.name.lower()]
        normal = [p for p in files if "exhibit13" not in p.name.lower()]
        chosen = (exhibit or normal)[0] if ticker == "WFC" else (normal or files)[0]
        record = {}
        catalogue = self.root / "data" / "filings_all_2020_2025.json"
        if catalogue.is_file():
            try:
                for row in json.loads(catalogue.read_text(encoding="utf-8-sig")).get("filings", []):
                    if row.get("ticker") == ticker and row.get("fiscal_year") == fy and row.get("status") == "found":
                        record = row
            except (OSError, ValueError):
                pass
        is_ex = "exhibit13" in chosen.name.lower()
        url = None if is_ex else record.get("document_url")
        if not (isinstance(url, str) and url.startswith("https://www.sec.gov/Archives/")):
            url = None
        return [_Filing(ticker, fy, chosen, record.get("accession_number"), url, "EX-13" if is_ex else "10-K")]

    def store(self, ticker: str, fy: int) -> tuple[FactStore, dict]:
        key = (ticker, fy)
        if key in self._stores:
            return self._stores[key]
        filing = self._filing(ticker, fy)
        try:
            store = load_store(filing.path, self.cache_dir)
        except (OSError, ValueError) as exc:
            raise Unavailable("NOT_IXBRL", f"Lecture iXBRL impossible pour {ticker} FY{fy}") from exc
        focus = store.meta.fiscal_year_focus
        if focus and focus != str(fy):
            raise Unavailable("FILING_PERIOD_MISMATCH",
                              f"{filing.path.name} déclare l'exercice {focus}, attendu {fy}")
        info = {"document": filing.path.name, "doc_type": filing.doc_type, "sha256": store.meta.sha256,
                "accession_number": filing.accession, "official_url": filing.source_url,
                "registrant": store.meta.registrant}
        self._stores[key] = (store, info)
        return store, info

    @staticmethod
    def fiscal_end(store: FactStore, fy: int) -> str:
        if store.meta.period_end and store.meta.period_end.startswith(str(fy)):
            return store.meta.period_end
        ends = Counter(f.period.end for f in store.facts
                       if f.dims == () and f.period.kind == "annual" and f.period.end.startswith(str(fy)))
        if not ends:
            raise Unavailable("NO_FISCAL_END", f"Fin d'exercice {fy} introuvable dans le rapport")
        return ends.most_common(1)[0][0]

    # -- extraction -----------------------------------------------------------
    @staticmethod
    def pick(store: FactStore, metric: Metric, end: str):
        kind = "annual" if metric.kind == "flow" else "instant"
        chosen = None
        for concept in metric.concepts:
            if store.conflict(concept, end):
                raise Unavailable("CONFLICTING_VALUES", f"{concept} : valeurs divergentes dans le rapport")
            facts = [f for f in store.find(concept, end=end, kind=kind) if f.unit == metric.xbrl_unit]
            if not facts:
                continue
            if len({f.value for f in facts}) > 1:
                raise Unavailable("AMBIGUOUS_CONCEPT", f"{concept} : plusieurs valeurs pour {end}")
            if chosen is None:
                chosen = facts[0]
            elif chosen.value != facts[0].value:
                raise Unavailable("AMBIGUOUS_CONCEPT",
                                  f"{chosen.concept} et {concept} diffèrent pour {end}")
        if chosen is None:
            raise Unavailable("NOT_REPORTED", f"{metric.label} : concept non publié pour {end}")
        return chosen

    def annual(self, ticker: str, fy: int, metric: Metric) -> FactResult:
        store, info = self.store(ticker, fy)
        end = self.fiscal_end(store, fy)
        fact = self.pick(store, metric, end)
        warnings = self._restatement(ticker, fy, metric, end, fact)
        return FactResult(metric.key, ticker, f"FY{fy}", fact.value, metric.unit, fact.period.start,
                          fact.period.end, "reported_xbrl", self._source(info, fact), warnings)

    def prior_instant(self, ticker: str, fy: int, metric: Metric) -> FactResult:
        """Valeur de bilan à la fin de l'exercice précédent (comparatif du même rapport)."""
        store, info = self.store(ticker, fy)
        end = _prior_year_end(self.fiscal_end(store, fy))
        fact = self.pick(store, metric, end)
        return FactResult(metric.key, ticker, f"FY{fy - 1}", fact.value, metric.unit, None, fact.period.end,
                          "reported_xbrl", self._source(info, fact))

    @staticmethod
    def _source(info: dict, fact) -> dict:
        return {**info, "concept": fact.concept, "fact_id": fact.fact_id, "context_id": fact.context_id,
                "decimals": fact.decimals, "displayed_times": fact.occurrences, "form": info.get("doc_type")}

    def _restatement(self, ticker, fy, metric, end, fact) -> list[str]:
        """Compare avec le comparatif du rapport suivant : détecte un retraitement."""
        try:
            nxt, _ = self.store(ticker, fy + 1)
        except Unavailable:
            return []
        try:
            later = self.pick(nxt, metric, end)
        except Unavailable:
            return []
        if later.value != fact.value:
            return [f"Valeur retraitée dans le rapport FY{fy + 1} : {later.value:,} (publiée initialement : "
                    f"{fact.value:,}). La valeur du rapport d'origine est utilisée."]
        return []


# ----------------------------------------------------------------------------- companyfacts (10-K/10-Q)

QUARTER_ENDS = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


class CompanyFactsSource:
    """Faits XBRL agrégés par la SEC (data.sec.gov companyfacts). Exercices calendaires uniquement."""

    def __init__(self, loader):
        self.loader = loader          # ticker -> dict (structure companyfacts), peut lever Unavailable

    def _obs(self, cf: dict, metric: Metric) -> list[tuple[str, dict]]:
        out = []
        units = "USD/shares" if metric.unit == "USD/share" else "USD"
        for concept in metric.concepts:
            tag = concept.split(":", 1)[1]
            for o in cf.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get(units, []):
                if isinstance(o.get("val"), (int, float)) and o.get("end"):
                    out.append((concept, o))
        return out

    @staticmethod
    def _days(o: dict) -> int | None:
        if not o.get("start"):
            return None
        return (date.fromisoformat(o["end"]) - date.fromisoformat(o["start"])).days

    def _latest(self, cands: list[tuple[str, dict]]):
        if not cands:
            return None
        if len({(c, repr(o["val"])) for c, o in cands}) > 1:
            # Plusieurs dépôts : on retient le plus récent (avenant/retraitement) et on le signale.
            pass
        return max(cands, key=lambda co: (co[1].get("filed", ""), co[1].get("accn", "")))

    def _result(self, metric: Metric, ticker: str, label: str, concept: str, o: dict, method: str, candidates=None):
        result = FactResult(metric.key, ticker, label, Decimal(repr(o["val"])), metric.unit, o.get("start"),
                          o["end"], method,
                          {"document": None, "doc_type": o.get("form"), "accession_number": o.get("accn"),
                           "filed": o.get("filed"), "concept": concept, "sha256": None, "official_url": None,
                           "form": o.get("form"), "fact_id": None, "context_id": None})
        if candidates and len({repr(item["val"]) for _, item in candidates}) > 1:
            result.warnings.append("Plusieurs valeurs ou versions SEC existent pour cette période ; le dépôt le plus récent est retenu et peut différer du tableau de bord. Rapprochement requis.")
        return result

    def annual(self, ticker: str, fy: int, metric: Metric) -> FactResult:
        cf = self.loader(ticker)
        end = f"{fy}-12-31"
        cands = [(c, o) for c, o in self._obs(cf, metric)
                 if o.get("form") in ("10-K", "10-K/A") and o["end"] == end
                 and (self._days(o) is None if metric.kind == "instant" else (self._days(o) or 0) in range(350, 381))]
        best = self._latest(cands)
        if best is None:
            raise Unavailable("NOT_REPORTED", f"{metric.label} FY{fy} absent des données SEC companyfacts")
        return self._result(metric, ticker, f"FY{fy}", best[0], best[1], "reported_companyfacts", cands)

    def quarter(self, ticker: str, fy: int, q: int, metric: Metric) -> FactResult:
        cf = self.loader(ticker)
        month, day = QUARTER_ENDS[q]
        end = date(fy, month, day).isoformat()
        label = f"Q{q} {fy}"
        if metric.kind == "instant":
            form = ("10-K", "10-K/A") if q == 4 else ("10-Q", "10-Q/A")
            cands = [(c, o) for c, o in self._obs(cf, metric)
                     if o.get("form") in form and o["end"] == end and self._days(o) is None]
            best = self._latest(cands)
            if best is None:
                raise Unavailable("NOT_REPORTED", f"{metric.label} {label} absent de companyfacts")
            return self._result(metric, ticker, label, best[0], best[1], "reported_companyfacts", cands)
        if q <= 3:
            cands = [(c, o) for c, o in self._obs(cf, metric)
                     if o.get("form") in ("10-Q", "10-Q/A") and o["end"] == end
                     and (self._days(o) or 0) in range(80, 101)]
            best = self._latest(cands)
            if best is None:
                raise Unavailable("NOT_REPORTED", f"{metric.label} {label} (3 mois) absent de companyfacts")
            return self._result(metric, ticker, label, best[0], best[1], "reported_companyfacts", cands)
        # T4 = exercice complet − (T1+T2+T3) : calcul, jamais une valeur publiée
        if metric.unit == "USD/share":
            raise Unavailable("NOT_ADDITIVE", "Le BPA du T4 n'est pas additif : non calculé")
        fy_res = self.annual(ticker, fy, metric)
        parts = [self.quarter(ticker, fy, i, metric) for i in (1, 2, 3)]
        value = fy_res.value - sum((p.value for p in parts), Decimal(0))
        return FactResult(metric.key, ticker, label, value, metric.unit, f"{fy}-10-01", end, "derived_q4",
                          {"concept": fy_res.source.get("concept"),
                           "inputs": [fy_res.source.get("accession_number")] +
                                     [p.source.get("accession_number") for p in parts],
                           "form": "10-K − somme des 10-Q", "doc_type": "derived", "document": None,
                           "sha256": None, "official_url": None},
                          ["T4 calculé : exercice complet moins T1+T2+T3 (non publié directement)."] +
                          [warning for part in (fy_res, *parts) for warning in part.warnings],
                          "derived")


class CompanyFactsLoader:
    """Charge companyfacts via httpx (SEC_USER_AGENT requis). Cache disque + mémoire."""

    def __init__(self, backend_root: Path, ciks: dict[str, int], client_factory=None, ttl: int = 86400):
        self.dir = Path(backend_root) / ".cache" / "sec_companyfacts"
        self.ciks, self.ttl = ciks, ttl
        self._client_factory = client_factory
        self._mem: dict[str, dict] = {}

    def __call__(self, ticker: str) -> dict:
        if ticker in self._mem:
            return self._mem[ticker]
        cik = self.ciks.get(ticker)
        if cik is None:
            raise Unavailable("UNKNOWN_CIK", f"CIK inconnu pour {ticker}")
        path = self.dir / f"CIK{int(cik):010d}.json"
        if frozen():
            from companyfacts_cache import read_cache
            try:
                data = read_cache(cik, self.dir.parents[1])
            except (OSError, ValueError) as exc:
                raise Unavailable("INVALID_SNAPSHOT", "Instantané Company Facts incorrect") from exc
            if data is None:
                raise Unavailable("MISSING_SNAPSHOT", "Instantané Company Facts local absent")
        elif path.is_file() and time.time() - path.stat().st_mtime < self.ttl:
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            # Charger explicitement la configuration de backend/.env lorsqu'elle existe.
            # Sans cela, `SEC_USER_AGENT` peut manquer dans le processus FastAPI.
            try:
                from dotenv import load_dotenv
                load_dotenv(self.dir.parents[1] / ".env", override=False)
            except ImportError:
                pass
            agent = os.getenv("SEC_USER_AGENT", "")
            if not agent or "example.com" in agent:
                raise Unavailable("SEC_USER_AGENT_MISSING",
                                  "Définir SEC_USER_AGENT dans backend/.env pour les données 10-Q")
            import httpx
            client = self._client_factory() if self._client_factory else httpx.Client(
                timeout=60, headers={"User-Agent": agent, "Accept": "application/json"})
            try:
                resp = client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json")
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:  # noqa: BLE001
                raise Unavailable("SEC_UNREACHABLE", f"Company Facts SEC indisponible pour {ticker}") from exc
            finally:
                client.close()
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(path)
        self._mem[ticker] = data
        return data


# ----------------------------------------------------------------------------- ratios DuoMind (NIM/CET1)

class RatiosReference:
    """Lecture seule des ratios NIM/CET1 déjà contrôlés par DuoMind (aucun recalcul).

    Source préférée : `api_couverture_nim_cet1.load_coverage()` (curated + pilote SEC + revues).
    Repli : CSV `duomind_ratios_sources_controlees_2020_2025.csv`. Un `loader` peut être injecté (tests).
    """

    FILE = "duomind_ratios_sources_controlees_2020_2025.csv"
    STRONG = ("CROSS_CHECKED", "MATCHED_EXACT", "REFERENCE_MANUELLE", "SOURCE_REVUE_MANUELLEMENT")
    # Revue automatique / provisoire != vérification humaine : on ne publie pas ces chiffres.
    USABLE_WEAK = ()

    def __init__(self, backend_root: Path, loader=None):
        self.root = Path(backend_root)
        self.path = self.root / "data" / self.FILE
        self._loader = loader
        self._items: dict[tuple[str, int, str], dict] | None = None
        self.origin = "none"

    def _load(self):
        if self._items is not None:
            return
        rows = None
        if self._loader is not None:
            try:
                rows = self._loader()
                self.origin = "injected_loader"
            except Exception as exc:
                raise Unavailable("RATIO_SOURCE_ERROR", f"Le lecteur de ratios a échoué : {type(exc).__name__}") from exc
        else:
            import sys
            if str(self.root) not in sys.path:
                sys.path.insert(0, str(self.root))
            module = None
            for name in ("duomind_ratio_coverage", "api_couverture_nim_cet1"):
                try:
                    module = importlib.import_module(name)
                    break
                except ModuleNotFoundError as exc:
                    if exc.name != name:
                        raise Unavailable("RATIO_SOURCE_ERROR", f"Dépendance du lecteur {name} absente : {exc.name}") from exc
            if module is not None:
                try:
                    rows = module.load_coverage()
                    self.origin = module.__name__ + ".load_coverage"
                except Exception as exc:
                    # Ne pas contourner un contrôle d'intégrité raté via un CSV non vérifié.
                    raise Unavailable("RATIO_SOURCE_ERROR", f"Contrôle des ratios indisponible : {type(exc).__name__}") from exc
            else:
                rows = self._csv_rows()
                self.origin = "csv_without_coverage_module" if rows else "none"
        self._items = {}
        for row in rows or []:
            try:
                key = (row["bank"], int(row["year"]), str(row["metric"]).lower())
            except (KeyError, ValueError, TypeError):
                continue
            if key in self._items:
                raise Unavailable("RATIO_SOURCE_ERROR", f"Ratio dupliqué : {key}")
            self._items[key] = row

    def _csv_rows(self) -> list[dict]:
        if not self.path.is_file():
            return []
        out = []
        with self.path.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    float(r["value_pct"])
                except (KeyError, ValueError):
                    continue
                out.append({"bank": r["bank"], "year": r["year"], "metric": r["metric"], "value_pct": r["value_pct"],
                            "status": r.get("status", ""), "quality_note": r.get("quality_note"),
                            "methodology": r.get("methodology"),
                            "source": {"document": r.get("source_document"), "accession_number": r.get("filing_accession"),
                                       "sha256": r.get("source_sha256"), "url": None}})
        return out

    def _verify_comparison_evidence(self, source: dict, basis: object) -> bool:
        """Vérifie le document local et l'extrait associé au profil revu."""
        if not isinstance(basis, dict) or basis.get('reviewed') is not True:
            return False
        document, digest = source.get('document'), source.get('sha256')
        quote = basis.get('evidence_excerpt')
        if (not isinstance(document, str) or Path(document).name != document
                or not isinstance(digest, str) or not isinstance(quote, str) or len(quote.strip()) < 15):
            return False
        path = self.root / '.cache' / 'sec_filings_catalogue' / document
        if path.is_symlink() or not path.is_file():
            return False
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                return False
            from duomind_research.indexer import visible_text
            return ' '.join(quote.casefold().split()) in ' '.join(visible_text(raw).casefold().split())
        except (OSError, ValueError):
            return False

    def annual(self, ticker: str, fy: int, metric: Metric) -> FactResult:
        self._load()
        row = self._items.get((ticker, fy, metric.key))
        label = f"{metric.label} {ticker} FY{fy}"
        if row is None or row.get("value_pct") in (None, ""):
            note = (row or {}).get("quality_note") or "absent du jeu de données DuoMind (absent ≠ non publié par la banque)"
            raise Unavailable("NOT_IN_REFERENCE", f"{label} : {note}")
        status = str(row.get("status", ""))
        strong = any(k in status for k in self.STRONG)
        if row.get("integrity_snapshot_ok") is False:
            raise Unavailable("BLOCKED_SOURCE_INTEGRITY", f"{label} : contrôle d'intégrité de la source échoué")
        if not strong:
            raise Unavailable("NOT_VALIDATED", f"{label} : revue humaine ou contrôles insuffisants (statut {status}) — non utilisée")
        try:
            pct = Decimal(str(row["value_pct"]))
            if not pct.is_finite() or not Decimal(0) < pct < Decimal(100):
                raise ValueError("pourcentage hors bornes")
        except (ValueError, ArithmeticError) as exc:
            raise Unavailable("INVALID_RATIO", f"{label} : pourcentage invalide") from exc
        src = row.get("source") or {}
        warn = [f"Ratio publié lu dans le jeu de données DuoMind (statut {status})."]
        if not strong:
            warn.append("Revue humaine indépendante non réalisée pour cette valeur.")
        confidence = ('manual_reference' if 'REFERENCE_MANUELLE' in status else
                      'documentary_review' if 'SOURCE_REVUE_MANUELLEMENT' in status else 'cross_checked')
        return FactResult(metric.key, ticker, f"FY{fy}", pct, "pct", None, f"{fy}-12-31",
                          "reference_dataset",
                          {"document": src.get("document"), "doc_type": "10-K", "sha256": src.get("sha256"),
                           "accession_number": src.get("accession_number"), "official_url": src.get("url"),
                           "concept": f"DuoMind:{metric.key.upper()}", "fact_id": None, "context_id": None,
                           "form": "10-K", "excerpt": (row.get("methodology") or "")[:300] or None,
                           "quality_status": status, "comparison_basis": row.get("comparison_basis"),
                           "comparison_proof_verified": self._verify_comparison_evidence(src, row.get("comparison_basis"))}, warn, confidence)
