# DuoMind Finance Intelligence — Benchmark stage54-v4-final

Campagne locale du 16 décembre 2026. Les 80 exécutions des 50 questions originales ont été réalisées. Les 70 exécutions évaluables satisfont les contrôles programmés. Les dix réponses libres sans sources restent hors score. Cette campagne ne mesure ni un taux de vérité universel ni une certification de la qualité sémantique.

## 1. Population et résultats

| Groupe | Exécutions | Réussites v1 | Réussites v2 | Réussites v4 | Médiane v4 (ms) |
|---|---:|---:|---:|---:|---:|
| Finance déterministe | 10 | 10 | 10 | 10 | 163,64 |
| Comparaison | 10 | 10 | 10 | 10 | 160,13 |
| RAG extractif | 10 | 9 | 10 | 10 | 17,42 |
| Tools Once | 10 | 0 | 0 | 10 | 379,495 |
| Tools + Reflection | 10 | 7 | 7 | 10 | 370,25 |
| Analyse mixte | 10 | 10 | 10 | 10 | 49,255 |
| Clarification | 10 | 10 | 10 | 10 | 1,415 |
| LLM seul | 10 | Hors score | Hors score | Hors score | 1 494,115 |
| Total évaluable | 70 | 56 | 57 | 70 | — |

Une question documentaire donne quatre exécutions. Les autres questions en donnent une. L'unité statistique est donc l'exécution et les résultats ne sont pas indépendants. La comparaison utilise les textes et les couples question/stratégie de v1 sans changement. V2 a réévalué les réponses v1. Les dix réponses inédites de v3 sont traitées dans une section séparée. V4 correspond à une nouvelle campagne, sans réemploi des réponses v1 à v3.

## 2. Mise en œuvre et préflight

- Sauvegarde initiale de 37 fichiers avec empreintes et relevé supplémentaire des 42 HTML et des fichiers SQLite, WAL et SHM. Les vérifications avant et après campagne confirment leur intégrité.
- Préflight des 50 textes et 80 clés d'exécution, des 33 références XBRL distinctes et de 22 documents annuels contrôlés. Relecture ciblée de quatre réponses du pilote (Q26 et N5) avant la campagne.
- Les mesures financières et mixtes reprennent les critères du lanceur historique. La vérification couvre la valeur USD, l'unité, le ticker, l'exercice, le concept, le nom du document, son empreinte et les identifiants de fait et de contexte XBRL, avec les règles d'équivalence existantes. Les 50 occurrences attendues concernent les actifs et passifs totaux. Elles ne couvrent pas tous les indicateurs de l'application.
- Les requêtes SQL existantes ouvrent l'index en lecture seule immuable avec journal WAL vide. Les textes et empreintes sont contrôlés sur le catalogue, les audits et les HTML locaux. Les annexes EX-13 nécessitent la preuve du rattachement au 10-K. La reconstruction des passages réutilise le découpage de l'indexeur.
- Pour les replis de causalité, v4 vérifie le motif, le statut, l'absence d'affirmations validées, le bandeau exact, le nombre et l'ordre des références et le contenu complet reconstruit. Seul le bandeau reconnu est adapté en mémoire pour la lecture par le parseur v2. Le texte de chaque citation reste intact. Un repli échoue toujours au critère de génération.
- Un point de reprise JSON par exécution enregistre les données et deux empreintes (configuration, résultat). Le lanceur vérifie le protocole, la clé, le texte et les empreintes avant de reprendre. Un fichier temporaire incomplet ne vaut pas résultat. Un checkpoint incompatible bloque la reprise. Un appel interrompu avant écriture complète peut être répété. La campagne a abouti en une seule exécution. Le mécanisme de reprise a été testé séparément.

## 3. Nature des réponses et contrôles

| Mode | Sortie observée | Contrôle |
|---|---|---|
| RAG | Trois extraits par réponse, aucun appel LLM | 30/30 citations affichées authentifiées |
| Tools Once | Sélection de deux identifiants par Ollama, restitution exacte par Python | 20/20 citations authentifiées |
| Tools + Reflection | Même sélection avec une seconde tentative autorisée | 20/20 citations authentifiées |
| Mixte | Finance déterministe et deux restitutions documentaires par question | 60/60 citations authentifiées |
| LLM seul | Texte libre sans corpus, sans vérification documentaire | 10 réponses non notées |

Les 50 valeurs et les 50 provenances financières attendues sont conformes. Les 130 occurrences de citations affichées correspondent aux sources admissibles. Les 50 blocs avec sources (30 documentaires et 20 mixtes) contiennent le thème lexical attendu. Les 122 correspondances thématiques additionnent les identifiants de passages cités distincts dans chaque réponse. Plusieurs phrases peuvent provenir du même passage. Les identifiants locaux se répètent entre les réponses.

Le modèle choisit des phrases parmi celles proposées via un schéma JSON contraint. Python vérifie les identifiants, les bornes, le texte et l'exercice documentaire. Le statut interne generated_grounded_checks_passed désigne ici une sélection assistée par modèle. Les phrases ne sont pas des synthèses financières rédigées librement. Les réponses libres sont conservées pour examen qualitatif. Par exemple, Q26 développe WFC en World Financial Council et ne fournit pas la preuve SEC attendue. Aucun score de justesse ne leur est attribué.

## 4. Comparaison des stratégies avec outils

| Mesure sur 20 exécutions | v1 | v2 | v4 |
|---|---:|---:|---:|
| Réussites enregistrées | 7 | 7 | 20 |
| Appels au modèle | 29 | 29 | 20 |
| Rejets consignés, hors répétition dans le retour de Reflection | 63 | 63 | 0 |
| Demandes de révision | 9 | 9 | 0 |
| Corrections abouties | 6 | 6 | 0 |
| Réponses partielles | 2 | 2 | 0 |
| Replis | 13 | 13 | 0 |

V4 totalise 30 appels au modèle en incluant les dix générations libres. Les 80 appels aux outils dénombrés par le lanceur correspondent aux étapes de l'assistant et aux récupérations documentaires, sans inclure les requêtes techniques de contrôle du modèle.

Les dix paires présentent les mêmes plans, passages ordonnés, paramètres et empreintes de première requête. Les dix paires ont affiché des réponses identiques. Toutes les sélections ont réussi dès la première tentative. L'utilité marginale de la révision sur v4 reste indéterminée. Le changement simultané de classement applicatif et de sélection empêche de séparer leurs effets. La baisse des rejets dépend aussi du passage de la recopie libre au choix d'identifiants.

Pour Q26, v4 valide RAG et les deux sélections. Les deux stratégies assistées citent S3-P1 et S4-P2 de l'annexe de Wells Fargo, exercice 2022, sur la gestion et la surveillance du risque de crédit.

## 5. Chargement et latences

Ollama 0.40.22 local, llama3.2:3b, empreinte a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72. Pour les deux stratégies avec outils, température 0, contexte 8 192, limite de 200 tokens, délai de 18 secondes par appel. Le maximum est une tentative pour Once et deux pour Reflection. Les deux stratégies restent adjacentes et commencent chacune cinq fois. Les dix générations libres ont été regroupées à la fin pour limiter les changements de contexte. Elles reprennent le réglage v1 de température 0, limite de 120 tokens et délai de 90 secondes.

| Stratégie documentaire | Médiane v1 (ms) | Médiane v4 (ms) |
|---|---:|---:|
| RAG | 53 | 17,42 |
| Tools Once | 14 078 | 379,495 |
| Tools + Reflection | 5 112 | 370,25 |
| LLM seul | 9 798,5 | 1 494,115 |

L'état local est relevé avant et après chaque exécution avec modèle. À Q21, premier appel Tools Once, le modèle n'était pas résident. Cette exécution a pris 4 775,42 ms. Les 19 autres sélections ont commencé avec un contexte résident de 8 192. Le contexte observé passe à 4 096 après la première génération libre. Sur les neuf paires hors Q21, les médianes de première et seconde position sont respectivement 439,32 et 335,87 ms. Les effets de cache, d'ordre, de charge et de longueur ne sont pas isolés. Aucun avantage de latence ne peut être attribué à la Reflection.

Les durées sont locales. Le temps des sélections et du RAG s'arrête à la réponse du cœur applicatif avant vérification indépendante. La mesure des parcours assistant comprend leur évaluation avec références déjà préparées. Les temps du préflight, de chargement des preuves HTML par l'évaluateur et du rendu web ne sont pas des latences navigateur. Les modalités de mesure et de préchargement diffèrent de v1. Les comparaisons temporelles restent descriptives.

## 6. Cinq questions inédites du pilote v3, hors campagne

| Cas | Thème | Once (ms) | Reflection (ms) | Verdict pour chaque stratégie |
|---|---|---:|---:|---|
| N1 | BAC 2023, liquidité | 643,33 | 357,76 | Sélection validée |
| N2 | Citi 2024, risque opérationnel, FR | 516,67 | 519,14 | Sélection validée |
| N3 | MS 2023, risque de marché | 575,54 | 568,22 | Sélection validée |
| N4 | WFC 2021, risque de crédit, FR | 535,38 | 575,67 | Sélection validée |
| N5 | JPM 2024, causalité du résultat net | 35,49 | 35,85 | Repli sans appel LLM |

Les résultats archivés ont été relus avec l'évaluateur v4 sans nouvel appel LLM. Les latences restent celles de v3. Huit sélections validées sur dix, deux replis, huit appels LLM historiques. N5 conserve le motif NO_EXPLICIT_INCOME_DRIVER. Les trois extraits de chaque repli sont désormais reconnus contre zéro par le parseur historique. Les deux verdicts restent négatifs. L'absence de cause dans les phrases admissibles ne prouve pas son absence du rapport annuel.

## 7. Tests et reproduction

Les 14 tests spécifiques v4 ont réussi avant campagne. Les 127 autres tests ciblés ont réussi après la campagne, avec un avertissement Starlette sur la dépréciation de httpx dans TestClient. La première collecte de cette seconde série a rencontré une dépendance groq absente du Python système. L'exécution réussie a utilisé l'interpréteur du backend avec pytest fourni par l'installation système. Aucun appel Groq ou service payant.

Depuis Etape-54 sous Windows, la première commande réalise le préflight, la deuxième exécute ou reprend la campagne après préflight et la troisième rapproche les preuves hors ligne. Conserver les fichiers de référence de la sauvegarde 54.19.

```powershell
& .\backend\.venv\Scripts\python.exe -B backend\benchmark_final_v4.py
& .\backend\.venv\Scripts\python.exe -B backend\benchmark_final_v4.py --run
& .\backend\.venv\Scripts\python.exe -B backend\report_benchmark_v4.py
```

Les JSON et CSV complets, les 80 points de reprise, la configuration, les tableaux comparatifs et le manifeste SHA-256 sont joints. Les contrôles automatiques de provenance, de fidélité et de correspondance lexicale ne remplacent pas une évaluation sémantique indépendante. Le pilote et la campagne n'établissent pas la généralisation à des questions arbitraires ou la faisabilité d'un hébergement gratuit.
