# 54.18.A — Réévaluation documentaire hors ligne

Le 16 décembre 2026, le protocole `stage54-v2-rescore` a réévalué les réponses conservées de `stage54-v1`. Les deux exports v1 sont inchangés. Les 80 lignes de chaque nouvel export reprennent les latences, appels, statuts et traces d’origine. Aucune nouvelle génération ni interrogation de SQLite.

## Périmètre

- 30 réponses documentaires avec sources SEC réévaluées.
- 20 blocs documentaires des 10 comparaisons mixtes vérifiés. Les décisions financières XBRL sont reprises à l’identique.
- 40 lignes conservées, dont les 10 LLM seuls sans verdict et les 30 cas financiers, de comparaison ou de clarification.
- `success_v1` garde le verdict antérieur. `rescore_scope` précise le périmètre. `checks_v1` conserve les anciens contrôles au niveau documentaire concerné.

## Méthode

Le catalogue annuel, les audits de téléchargement et de sélection, les HTML locaux et leurs empreintes déterminent le référentiel. Pour une EX-13, le rapport annuel de l’exercice doit être relié par un lien de la ligne 13 du tableau du formulaire principal vérifié. Le répertoire SEC, le CIK, le numéro de dépôt et les métadonnées auditées doivent correspondre. Une annexe non démontrée est refusée.

Chaque passage est confronté aux fragments reconstruits depuis le HTML avec les fonctions pures de normalisation et découpage de l’indexeur. Chaque extrait affiché doit être une sous-chaîne exacte du passage associé à sa référence. Les contrôles d’identité et de provenance sont distincts de la résolution des références. La correspondance thématique reste lexicale sur le passage cité. Elle ne mesure ni l’exhaustivité ni la validité sémantique de la réponse.

## Résultats

| Mesure | v1 | v2 |
|---|---:|---:|
| Citations avec document admis, hors blocs mixtes | 70/79 | 79/79 |
| RAG | 9/10 | 10/10 |
| Tools Once | 0/10 | 0/10 |
| Tools + Reflection | 7/10 | 7/10 |
| Stratégies documentaires avec SEC | 16/30 | 17/30 |
| Cas mixtes | 10/10 | 10/10 |
| Total des verdicts évaluables, résultats repris inclus | 56/70 | 57/70 |

Seul Q26 RAG change de verdict. Les trois stratégies SEC de Q26 résolvent chacune trois références à l’annexe officielle. Les deux réponses génératives restent des replis. Les 139 extraits affichés contrôlés se répartissent entre RAG (30), replis (39), générations acceptées (10) et blocs mixtes (60). Ce sont des occurrences, avec réutilisation possible des mêmes passages. Aucun des 13 replis n’est compté comme génération validée.

## Reproduction et contrôles

Depuis la racine de Etape-54, la commande suivante contrôle les empreintes, compare les champs et rapproche les deux formats.

```powershell
& .\backend\.venv\Scripts\python.exe -B preuves-etape54\verify_rescore.py
```

Le script `backend/rescore_documentary.py` utilise exclusivement les entrées v1 aux empreintes attendues. L’écriture des exports v2 est exclusive. Le script refuse d’écraser les fichiers présents. Le lanceur historique `benchmark_50.py` reste associé à v1.

Les 25 tests de `backend/tests/test_documentary_reference.py` ont réussi avec le Python système. L’environnement virtuel du backend ne contient pas pytest. Les tests utilisent une banque fictive et des fichiers synthétiques isolés. La réévaluation réelle et la vérification des exports utilisent le Python de l’environnement virtuel.

La preuve de rattachement est volontairement limitée aux formats reconnus par ces audits et au tableau d’annexes reconnu. Un autre format nécessiterait une preuve équivalente. Aucun nouveau téléchargement SEC, reclassement BM25 ou changement du pipeline de génération n’a eu lieu.
