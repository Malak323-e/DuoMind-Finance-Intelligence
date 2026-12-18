"""DuoMind - couverture NIM/CET1, 6 banques, 2020-2025.

Les valeurs proviennent EXCLUSIVEMENT des references curatees deja en place,
 du pilote SEC documente, ou d'un CSV de valeurs verifiees manuellement avec
 integrite de source. La recherche automatique genere des candidats, jamais
 des ratios publies automatiquement. Aucune ecriture de donnees par l'API.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import re
from collections import Counter
from pathlib import Path, PureWindowsPath

from fastapi import APIRouter, HTTPException, Query

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
BANKS = ('JPM', 'BAC', 'WFC', 'C', 'GS', 'MS')
YEARS = range(2020, 2026)
METRICS = ('NIM', 'CET1')
STAGING = DATA / 'duomind_nim_cet1_staging_2020_2025.csv'
PROVENANCE = DATA / 'duomind_nim_cet1_provenance_check_2020_2025.csv'
REVIEWED = DATA / 'duomind_ratios_approved_2020_2025.csv'
DISCOVERY = DATA / 'duomind_couverture_nim_cet1_6banques_2020_2025.csv'
CATALOGUE = ROOT / '.cache' / 'sec_filings_catalogue'
router = APIRouter(prefix='/api/finance', tags=['DuoMind - Ratios & Quality'])


def _csv(path: Path):
    if not path.exists():
        return []
    try:
        with path.open(newline='', encoding='utf-8-sig') as handle:
            return list(csv.DictReader(handle))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ValueError(f'CSV illisible : {path.name}') from exc


def _name(path):
    if not path:
        return None
    return PureWindowsPath(str(path).replace('/', '\\')).name or None


def _percent(value):
    try:
        if value is None or str(value).strip() == '':
            return None
        from decimal import Decimal
        n = Decimal(str(value).replace(',', '.').strip())
        if not n.is_finite() or not Decimal('0') < n < Decimal('100'):
            raise ValueError('Pourcentage hors limites')
        return float(n)
    except Exception as exc:
        raise ValueError('Pourcentage source invalide') from exc


def _key(bank, year, metric):
    bank, metric = str(bank).strip().upper(), str(metric).strip().upper()
    year = int(year)
    if bank not in BANKS or year not in YEARS or metric not in METRICS:
        raise ValueError(f'Banque/annee/indicateur invalide : {bank}/{year}/{metric}')
    return bank, year, metric


def _constants():
    """Lecture de constantes, sans execution d'un autre module FastAPI."""
    path = ROOT / 'regulatory_metrics.py'
    tree = ast.parse(path.read_text(encoding='utf-8-sig'), filename=path.name)
    result = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id in ('REGULATORY_DATA', 'FILINGS', 'TABLES'):
                    result[target.id] = ast.literal_eval(node.value)
    if not all(name in result for name in ('REGULATORY_DATA', 'FILINGS', 'TABLES')):
        raise ValueError('Constantes reglementaires incompletes')
    return result


def _add(store, key, row):
    if key in store:
        raise ValueError(f'Doublon ou conflit de definitions pour {key}')
    store[key] = row


def _curated(store):
    tables = _constants()
    for bank, annual in tables['REGULATORY_DATA'].items():
        for year, metrics in annual.items():
            for name, raw in metrics.items():
                key = _key(bank, year, name)
                value = _percent(raw)
                filing = tables['FILINGS'].get(bank, {}).get(year, {})
                label = tables['TABLES'].get(bank, {}).get(name, '')
                _add(store, key, {
                    'value_pct': value, 'status': 'REFERENCE_MANUELLE',
                    'quality_note': 'Jeu de reference saisi manuellement. Ratio publie dans le document indique, pas de certification independante.',
                    'source': {
                        'document': None, 'accession_number': filing.get('accession'),
                        'filing_year': year, 'table': label, 'row': None,
                        'url': filing.get('url'), 'sha256': None,
                    },
                    'comparison': None,
                    'methodology': 'CET1 standardized / groupe consolide' if key[2] == 'CET1' else 'Net interest yield - banque specifique',
                    'review_required': False, 'integrity_snapshot_ok': None,
                })


def _pilot(store):
    rows = _csv(STAGING)
    if not rows:
        return
    required = {'bank', 'year', 'metric', 'value_pct', 'staging_class',
                'source_file', 'source_filing_year', 'source_table_id', 'source_row_id'}
    if not required.issubset(rows[0]):
        raise ValueError('Colonnes du pilote manquantes')
    proof_rows = _csv(PROVENANCE)
    proofs = {}
    for p in proof_rows:
        key = _key(p['bank'], p['year'], p['metric'])
        if key in proofs:
            raise ValueError(f'Doublon provenance {key}')
        proofs[key] = p
    for r in rows:
        key = _key(r['bank'], r['year'], r['metric'])
        if key[0] not in ('WFC', 'C'):
            raise ValueError(f'Banque inattendue dans le pilote {key}')
        status = r['staging_class'].strip()
        if not status or not r['source_file'].strip():
            raise ValueError(f'Preuve primaire absente {key}')
        proof = proofs.get(key)
        integrity = bool(proof and proof.get('primary_sha_check') == 'HASH_OK' and
            proof.get('comparison_sha_check') in ('HASH_OK','NOT_APPLICABLE') and
            proof.get('staging_class') == status)
        explicit_bad_hash = bool(proof and not integrity)
        value = None if explicit_bad_hash else _percent(r['value_pct'])
        if explicit_bad_hash:
            status = 'BLOCKED_SOURCE_INTEGRITY'
        source = {'document': _name(r['source_file']), 'accession_number': None,
                  'filing_year': int(r['source_filing_year']), 'table': r['source_table_id'],
                  'row': r['source_row_id'], 'url': None, 'sha256': r.get('source_sha256') or None}
        comparative = {'document': _name(r.get('comparison_file')), 'value_pct': _percent(r.get('comparison_pct')),
                       'filing_year': int(r['comparison_filing_year']) if r.get('comparison_filing_year') else None,
                       'table': r.get('comparison_table_id') or None}
        _add(store, key, {
            'value_pct': value, 'status': status,
            'quality_note': (r.get('notes') or '').strip() or 'Pilote SEC : references non certifiees.',
            'source': source, 'comparison': comparative,
            'methodology': (r.get('selection_reason') or '').strip(),
            'review_required': status != 'CROSS_CHECKED_TWO_FILINGS' or not integrity,
            'integrity_snapshot_ok': integrity,
        })
    if len(rows) != 24:
        raise ValueError('Jeu pilote incomplet : 24 observations attendues')


def _reviewed(store):
    """Seules les valeurs SIGNEES + document local SHA256 + bonne definition passent.

    Aucun candidat decouvert automatiquement ne devient une valeur affichee.
    """
    rows = _csv(REVIEWED)
    if not rows:
        return
    required = {'bank', 'year', 'metric', 'value_pct', 'source_document', 'source_table',
        'source_row', 'source_sha256', 'reviewer_confirmed', 'methodology', 'validation_note'}
    if not required.issubset(rows[0]):
        raise ValueError('Colonnes manquantes dans le fichier de validation')
    for r in rows:
        key = _key(r['bank'], r['year'], r['metric'])
        if r['reviewer_confirmed'].strip().upper() != 'YES':
            continue
        filename = _name(r['source_document'])
        if not filename or filename != r['source_document'].strip() or not filename.lower().endswith('.html'):
            raise ValueError(f'Document local invalide pour {key}')
        if not re.match(rf'^{key[0]}_{key[1]}_', filename, re.I):
            raise ValueError(f'Document hors perimetre pour {key}')
        sha = r['source_sha256'].strip().lower()
        if not re.fullmatch('[a-f0-9]{64}', sha):
            raise ValueError(f'Empreinte SHA256 manquante pour {key}')
        path = CATALOGUE / filename
        if not path.is_file():
            raise ValueError(f'Document source absent pour {key}: {filename}')
        h = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(block)
        if h.hexdigest() != sha:
            raise ValueError(f'Empreinte differente : {key}')
        method = r['methodology'].strip()
        if key[2] == 'CET1' and not (re.search('standardized', method, re.I) and re.search('consolid', method, re.I)):
            raise ValueError(f'CET1: standardized/consolide non etablis pour {key}')
        if key[2] == 'NIM' and not re.search(r'net interest (?:margin|yield)', method, re.I):
            raise ValueError(f'NIM: definition non etablie pour {key}')
        if not r['source_table'].strip() or not r['source_row'].strip() or not r['validation_note'].strip():
            raise ValueError(f'References insuffisantes pour {key}')
        # Controle de coherence supplementaire : le ratio signe doit vraiment
        # apparaitre dans la ligne HTML mentionnee (sans imposer sa colonne).
        try:
            from bs4 import BeautifulSoup
            table_index = int(r['source_table'])
            row_index = int(r['source_row'])
            if table_index < 0 or row_index < 0:
                raise ValueError('indices negatifs')
            soup = BeautifulSoup(path.read_bytes(), 'lxml')
            tables = soup.find_all('table')
            trs = tables[table_index].find_all('tr')
            tr = trs[row_index]
            cells = [c.get_text(' ', strip=True) for c in tr.find_all(['td','th'], recursive=False)]
            if not cells:
                raise ValueError('ligne sans cellule')
            target = _percent(r['value_pct'])
            actual = []
            for cell in cells:
                text = cell.replace(',', '').replace('\xa0', ' ').strip()
                for token in re.findall(r'(?<!\d)\d{1,2}(?:\.\d{1,3})?(?!\d)', text):
                    actual.append(float(token))
            if not any(abs(target - value) < 0.005 for value in actual):
                raise ValueError('valeur non retrouvee dans les cellules de la ligne')
        except (IndexError, ValueError, ImportError) as exc:
            raise ValueError(f'Preuve tableau/ligne/valeur invalide pour {key}') from exc
        _add(store, key, {
            'value_pct': _percent(r['value_pct']),
            'status': 'SOURCE_REVUE_MANUELLEMENT',
            'quality_note': r['validation_note'].strip() + ' Controle documentaire interne, sans certification externe.',
            'methodology': method, 'review_required': False, 'integrity_snapshot_ok': True,
            'source': {'document': filename, 'filing_year': key[1], 'table': r['source_table'].strip(),
                       'row': r['source_row'].strip(), 'sha256': sha, 'accession_number': None, 'url': None},
            'comparison': None,
        })


def load_coverage():
    store = {}
    _curated(store)
    _pilot(store)
    _reviewed(store)
    from integration_ratios_sec_controles import add_scanned_rows
    add_scanned_rows(store, _add, _key, _percent, CATALOGUE)
    candidates = {}
    for r in _csv(DISCOVERY):
        try:
            key = _key(r.get('bank'), r.get('year'), r.get('metric'))
        except (ValueError, TypeError):
            continue
        candidates[key] = r
    items = []
    for bank in BANKS:
        for year in YEARS:
            for metric in METRICS:
                key = (bank, year, metric)
                if key in store:
                    fact = store[key]
                    items.append({'bank': bank, 'year': year, 'metric': metric, **fact})
                else:
                    discovered = candidates.get(key, {})
                    gs_ms = metric == 'NIM' and bank in ('GS', 'MS')
                    status = 'DEFINITION_A_VERIFIER' if gs_ms else 'SOURCE_A_VALIDER'
                    msg = ('NIM non etabli comme comparable pour cet etablissement; ne pas le remplacer par un spread.'
                           if gs_ms else 'Ratio non valide dans notre jeu de donnees. Examiner les passages SEC candidats.')
                    items.append({'bank': bank, 'year': year, 'metric': metric,
                      'value_pct': None, 'status': status, 'quality_note': msg,
                      'review_required': True, 'integrity_snapshot_ok': None,
                      'source': {'document': _name(discovered.get('source')), 'accession_number': None,
                          'filing_year': year, 'table': None, 'row': None, 'sha256': None, 'url': None},
                      'comparison': None, 'methodology': None})
    return items


@router.get('/ratio-coverage')
def get_ratio_coverage(
    bank: str | None = Query(default=None),
    year: int | None = Query(default=None, ge=2020, le=2025),
    metric: str | None = Query(default=None),
):
    if bank is not None and bank.upper() not in BANKS:
        raise HTTPException(400, 'Banque inconnue')
    if metric is not None and metric.upper() not in METRICS:
        raise HTTPException(400, 'Indicateur inconnu')
    try:
        all_rows = load_coverage()
    except (OSError, UnicodeError, ValueError, KeyError, SyntaxError) as exc:
        raise HTTPException(503, 'Référentiel de couverture SEC indisponible.') from exc
    items = [r for r in all_rows if (bank is None or r['bank'] == bank.upper())
             and (year is None or r['year'] == year)
             and (metric is None or r['metric'] == metric.upper())]
    return {'status': 'STAGING_WITH_DOCUMENTED_LIMITS', 'count': len(items),
            'total_perimeter': len(all_rows),
            'counts': dict(Counter(r['status'] for r in all_rows)),
            'scope': {'banks': list(BANKS), 'years': [2020, 2025], 'metrics': list(METRICS)},
            'warning': 'Concordance de rapports ou revue interne ne signifie pas certification independante.',
            'items': items}
