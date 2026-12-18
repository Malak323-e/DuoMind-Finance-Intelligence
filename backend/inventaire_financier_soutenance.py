"""Inventaire documentaire sans promotion de candidats ni modification des sources SEC.

Depuis backend : python inventaire_financier_soutenance.py
Le CSV produit est un dossier de revue, pas une entrée des API financières.
"""
import csv
from pathlib import Path

from api_couverture_nim_cet1 import load_coverage
from duomind_research.indexer import discover, sha256

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / 'docs' / 'inventaire_nim_cet1_2020_2025.csv'


def read_rows(name):
    with (ROOT / 'data' / name).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def main():
    coverage = load_coverage()
    filings = {(f.bank, f.year): f for f in discover(ROOT)}
    controlled = {(r['bank'], int(r['year']), r['metric']): r
                  for r in read_rows('duomind_ratios_sources_controlees_2020_2025.csv')}
    candidates = {(r['bank'], int(r['year']), r['metric']): r
                  for r in read_rows('duomind_ratios_points_a_verifier_2020_2025.csv')}
    terms = {(r['ticker'], int(r['year'])): r for r in read_rows('nim_terminology_audit_2020_2025.csv')
             if r['term'] == 'net_yield_on_earning_assets' and r['found'].lower() == 'true'}
    output = []
    for item in coverage:
        bank, year, metric = item['bank'], item['year'], item['metric']
        filing = filings.get((bank, year))
        source = item.get('source') or {}
        controlled_row = controlled.get((bank, year, metric), {})
        candidate = candidates.get((bank, year, metric), {})
        term = terms.get((bank, year), {}) if metric == 'NIM' else {}
        missing = item.get('value_pct') is None
        output.append({
            'bank': bank, 'year': year, 'metric': metric,
            'value_pct_existing': item.get('value_pct'), 'quality_status': item.get('status'),
            'review_required_existing': item.get('review_required'),
            'inventory_status': 'CANDIDAT_NON_VALIDE' if missing and (candidate or term) else
                                'INDISPONIBLE_OU_AMBIGU' if missing else 'VALEUR_EXISTANTE_A_REVOIR',
            'methodology_existing': item.get('methodology'), 'quality_note': item.get('quality_note'),
            'source_value_document': source.get('document'), 'source_value_accession': source.get('accession_number'),
            'source_value_sha256': source.get('sha256'), 'source_value_table': source.get('table'),
            'source_value_row': source.get('row'), 'source_value_url': source.get('url'),
            'filing_local_candidate': filing.path.name if filing else '',
            'filing_local_sha256': sha256(filing.path) if filing else '',
            'filing_local_url': filing.source_url if filing else '',
            'reported_label_candidate': controlled_row.get('reported_label', ''),
            'candidate_context': controlled_row.get('evidence_excerpt') or term.get('example_context') or candidate.get('reason', ''),
            'candidate_value_pct_not_approved': candidate.get('expected_pct', ''),
            'profile_reviewed': 'NO',
            'profile_note': 'Inventaire de candidats ; entité, période, définition, méthode et colonne à confirmer. Aucune comparabilité accordée.',
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)
    print(f'{len(output)} lignes ; valeurs existantes {sum(not x["value_pct_existing"] is None for x in output)} ; '
          f'candidats non validés {sum(x["inventory_status"] == "CANDIDAT_NON_VALIDE" for x in output)} ; {OUTPUT}')


if __name__ == '__main__':
    main()
