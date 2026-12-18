"""Politique prudente de comparaison NIM/CET1, fondée sur des preuves structurées.

Une égalité de libellé, unité ou exercice ne suffit pas. Les profils doivent
provenir de métadonnées documentaires revues, liées à chaque source ; aucun
profil n'est déduit d'un texte libre ni inventé pour les données existantes.
"""
from __future__ import annotations

import re

RATIOS = frozenset({'nim', 'cet1'})


def evaluate(metric: str, cells: list[dict], *, temporal: bool = False) -> dict:
    decision = {'metric': metric, 'allowed': False, 'reason': '', 'evidence': []}
    if len(cells) < 2 or any(c.get('status') != 'ok' for c in cells):
        decision['reason'] = 'Valeurs insuffisantes ou indisponibles.'
        return decision
    if temporal and len({c.get('ticker') for c in cells}) != 1:
        decision['reason'] = 'Une tendance exige la même entité pour chaque exercice.'
        return decision
    if not temporal and len({c.get('period') for c in cells}) != 1:
        decision['reason'] = 'Périodes différentes.'
        return decision
    fields = ('definition', 'methodology', 'period_basis', 'scope')
    fields += ('approach',) if metric == 'cet1' else ('fte', 'managed')
    profiles = []
    for c in cells:
        p = c.get('comparison_basis')
        if not isinstance(p, dict) or p.get('reviewed') is not True:
            decision['reason'] = 'Définition ou preuve méthodologique revue manquante.'
            return decision
        source = c.get('comparison_source') or {}
        fiscal_year = re.fullmatch(r'FY(20\d{2})', str(c.get('period') or ''))
        if (p.get('ticker') != c.get('ticker') or p.get('period') != c.get('period')
                or p.get('metric') != metric or p.get('scope') != 'consolidated'
                or p.get('period_basis') != 'annual'
                or not fiscal_year or c.get('period_end') != fiscal_year.group(1) + '-12-31'
                or not all(isinstance(p.get(f), str) and p[f].strip() and p[f].strip().casefold() not in
                           {'unknown', 'ambiguous', 'unknown/ambiguous', 'n/a', 'na', 'indisponible', 'à vérifier', 'a verifier'} for f in fields)
                or source.get('proof_verified') is not True
                or not isinstance(p.get('source_location'), str) or not p['source_location'].strip()
                or not isinstance(p.get('evidence_excerpt'), str)
                or len(p['evidence_excerpt'].strip()) < 15
                or not re.fullmatch(r'[0-9a-fA-F]{64}', str(source.get('sha256') or ''))
                or p.get('source_sha256') != source.get('sha256')
                or not source.get('document') or p.get('source_document') != source.get('document')):
            decision['reason'] = 'Périmètre, période, méthodologie ou provenance insuffisamment établis.'
            return decision
        if metric == 'cet1' and p['approach'] not in ('standardized', 'advanced'):
            decision['reason'] = 'Approche CET1 non établie.'
            return decision
        if metric == 'nim' and (p['fte'] not in ('fte', 'non_fte') or p['managed'] not in ('managed', 'reported')):
            decision['reason'] = 'Base FTE ou managed/non managed non établie.'
            return decision
        profiles.append(tuple(p[f].strip().casefold() for f in fields))
        decision['evidence'].append({'ticker': c['ticker'], 'period': c['period'],
                                     'source_document': p['source_document'], 'source_sha256': p['source_sha256'],
                                     'source_location': p['source_location'], 'evidence_excerpt': p['evidence_excerpt'],
                                     'basis': {f: p[f] for f in fields}})
    if len(set(profiles)) != 1:
        decision['reason'] = 'Définitions ou méthodologies incompatibles.'
        return decision
    decision.update(allowed=True, reason='Profils documentaires revus et compatibles ; contrôle interne, sans certification indépendante.')
    return decision
