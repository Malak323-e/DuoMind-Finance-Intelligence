# Étape 54.18.B — Pilote documentaire du 16 décembre 2026

## Protocole stage54-v3-pilot

Six questions ont été soumises chacune à Tools Once et Tools + Reflection. L’ordre a alterné entre les paires. Le script appelle ResearchOrchestrator.answer avec multi_agent=True et rank_passages=True, comme la route /agents/ask. Il mesure le cœur documentaire, sans serveur HTTP FastAPI, résumé d’interface ou temps de contrôle indépendant sur HTML. Les requêtes au serveur Ollama local sont incluses dans la latence.

Chaque paire utilise le même modèle local llama3.2:3b, la même température (0), le même contexte (8 192), la même limite de sortie sous schéma (200) et le même délai maximal (18 s par appel). Empreinte du modèle `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`. Les paramètres viennent du client applicatif. Les seules différences prévues entre les stratégies sont le nombre maximal de tentatives (1 ou 2) et la rétroaction conditionnelle lors de la seconde.

Le pilote compare le plan, les sources ordonnées, les paramètres et l’empreinte de la première requête lorsqu’elle existe. Les six paires sont concordantes. Les appels Ollama sont indépendants. Les lectures utilisent les requêtes de récupération applicatives, avec une ouverture SQLite en lecture seule immuable, sous condition de journal WAL vide. Aucun changement de classement ni de données.

Ollama sélectionne au plus deux identifiants. Le backend reconstruit la phrase par ses positions dans le passage indexé et contrôle la correspondance à l’affichage. L’exercice du rapport est une métadonnée distincte. Une date historique citée reste inchangée. Le référentiel de 54.18.A contrôle chaque réponse sur les HTML et audits originaux. Le pilote vérifie aussi l’identifiant, le texte et les bornes exactes. Aucun repli ne compte comme génération validée.

## Observations

| Cas | Sujet et exercice | Once, ms | Reflection, ms | Résultat commun |
|---|---|---:|---:|---|
| Q26 | WFC 2022, risque de crédit | 7 200,42 | 519,83 | Deux extraits validés |
| N1 | BAC 2023, gestion de la liquidité | 643,33 | 357,76 | Deux extraits validés |
| N2 | Citi 2024, risque opérationnel, FR | 516,67 | 519,14 | Deux extraits validés |
| N3 | MS 2023, expositions au risque de marché | 575,54 | 568,22 | Deux extraits validés |
| N4 | WFC 2021, risque de crédit, FR | 535,38 | 575,67 | Deux extraits validés |
| N5 | JPM 2024, causes de variation du résultat net | 35,49 | 35,85 | Repli sans appel au modèle |

Les formulations N1 à N5 sont absentes de v1. Chaque stratégie obtient 5/6 validations et 1/6 repli, avec 5 appels LLM, aucune affirmation rejetée après génération, aucune révision, aucune correction et aucune réponse partielle. La latence médiane sur les six questions est de 555,46 ms pour Once et de 519,49 ms pour Reflection. Sur les cinq questions avec modèle, elle est de 575,54 ms et de 519,83 ms. Le premier appel sur Q26 prend à lui seul 7 157,23 ms. L’état du cache et du chargement n’a pas été isolé. Ces mesures ne démontrent aucun avantage de vitesse d’une stratégie.

Pour Q26, les deux réponses retiennent S3-P1 et S4-P2 du rapport EX-13. Les phrases décrivent la surveillance des risques du portefeuille, notamment les concentrations, la qualité de crédit, les impayés et la valeur des garanties. Le comparatif v2 → v3 est de deux replis à deux sélections acceptées, de trois appels à deux et d’une révision à zéro. Le chemin de classement applicatif et le mode de sélection ont changé ensemble. Leur effet individuel reste indéterminé.

Sur N5, les six phrases candidates ne satisfont pas le contrôle explicite de causalité. Le pipeline renvoie NO_EXPLICIT_INCOME_DRIVER avant génération. Ce constat est limité aux candidats. Les passages de repli peuvent couvrir des périmètres financiers différents et ne justifient aucune conclusion causale. Le parseur v2 attend le bandeau de repli générique et marque zéro extrait affiché valide sur trois pour cette formulation spécifique. Le vérificateur complémentaire reproduit le bandeau et les passages attendus, vérifie chaque citation dans sa source authentifiée et confirme 3/3 par réponse. Les résultats bruts et les deux échecs sont conservés.

Les 20 extraits des sélections validées sont fidèles au texte indexé. Certains titres et numéros de page subsistent dans le HTML normalisé, notamment sur N1. Les résultats sont extractifs et leur conformité ne prouve pas une qualité sémantique générale. La Reflection a été testée sur des scénarios synthétiques de correction et d’échec, sans révision réelle dans cet échantillon.

## Vérification et conservation

- 81 tests ciblés réussis en 3,65 s, puis un test complémentaire réussi en 0,42 s sur le repli de causalité. Python système pour pytest, environnement virtuel du backend pour le pilote et le contrôle des exports.
- Les 19 fichiers sauvegardés figurent dans sauvegarde-54.18.B. Les seules modifications du code préexistant concernent grounded_pipeline.py. Les empreintes des sources v1/v2, des exports historiques et des fichiers SQLite, WAL et SHM sont inchangées.
- Les résultats complets sont dans benchmark-stage54-v3-pilot.json, le journal par paire dans le JSONL et le résumé dans le CSV. Le pilote refuse d’écraser ces résultats.
- Depuis la racine Etape-54, vérifier les résultats sans appel au modèle avec la commande suivante.

```powershell
& .\backend\.venv\Scripts\python.exe -B backend\verify_documentary_pilot.py
```

Le benchmark complet n’a pas été exécuté. Aucun service payant ni nouvelle dépendance n’a été ajouté. Le fonctionnement du modèle local ne préjuge pas de la disponibilité d’une infrastructure gratuite en ligne.
