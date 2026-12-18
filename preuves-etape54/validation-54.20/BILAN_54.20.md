# Étape 54.20 — Validation de l’Evaluation Lab

Le 16 décembre 2026, l’interface de la copie Etape-54 a été raccordée aux quatre campagnes conservées. Aucune campagne ni génération de modèle n’a été relancée. Le rapport académique et le PowerPoint restent inchangés.

## Consultation

Dans la plateforme, ouvrir **Qualité et évaluation** ou directement `/#evaluation-lab`. La vue Résultats présente v4, les comparaisons et les accès à Q26 et au pilote. Exécutions permet de sélectionner le protocole, de filtrer par question, stratégie ou résultat, puis d’ouvrir une fiche. Méthode explique les limites. Archives conserve les études antérieures à v1. Seul le contrôle JPM en direct des archives nécessite une API financière. Les liens SEC n’ouvrent le site officiel que sur action explicite.

## Données et résultats

Le script `frontend/scripts/export_evaluation.py` vérifie les SHA-256 des entrées, rapproche les lignes CSV et JSON et ne publie que les champs nécessaires. Les 252 enregistrements consultables se répartissent entre v1 (80), v2 (80), v3 (12) et v4 (80). V2 est une réévaluation de v1. Ces lignes ne représentent donc pas 252 expériences indépendantes. Les proportions, médianes et compteurs sont calculés dans `frontend/lib/evaluation.ts`. Le chargement de l’index est séparé du chargement des détails par campagne.

- 50 questions et 80 exécutions v4. Les 70 exécutions évaluables réussissent les contrôles automatiques. Les dix générations libres restent hors score. Le résultat ne certifie pas la pertinence sémantique.
- 50/50 valeurs financières et 50/50 provenances conformes, 130/130 occurrences de citations authentifiées. Les contrôles financiers portent sur les actifs et passifs totaux.
- Six corrections réussies en v1. Aucune révision requise en v4, sans mesure du bénéfice marginal de la Reflection. Les médianes locales dépendent entre autres de la résidence du modèle, de l’ordre et du cache.
- Q26 évolue de 0/3 à 1/3 puis 3/3 pour les stratégies SEC de v1, v2 et v4. Les cinq questions inédites de v3 restent séparées, avec huit réussites et deux replis. La relecture v4 des extraits N5 ne remplace pas les verdicts historiques.
- Les textes, libellés techniques et citations restent dans la langue enregistrée. Les fiches financières présentent les données observées lorsque la réponse narrative n’a pas été archivée.

## Vérifications

- 75 fichiers sauvegardés. Les manifestes historiques des protocoles et des entrées SEC et SQLite ont été contrôlés.
- Installation depuis le cache npm avec les versions verrouillées. Aucune nouvelle dépendance applicative.
- Build de production Next.js 16.4.6, TypeScript et ESLint ciblé réussis.
- 13 tests Node hors ligne réussis, dont cinq propres au Lab. Trois tests supplémentaires de Recherche SEC réussis après démarrage temporaire du routeur de recherche en lecture seule. L’essai initial de ces trois tests sans serveur avait échoué.
- Edge en mode sans fenêtre sur le build de production, à 320, 390, 768, 1 024, 1 280 et 1 440 pixels selon le parcours. Contrôles de largeur, navigation, langues, protocoles, recherche, pagination, filtres, preuves SEC, traces de correction et archives. Huit captures dans ce dossier. Aucun appel API ou externe observé sur le parcours du Lab, aucune exception non interceptée. Aucun téléphone physique testé.
- Les fichiers JSON et CSV dans `frontend/public/evaluation` sont des ressources statiques. Une modification future des exports officiels nécessite une nouvelle synchronisation et des empreintes concordantes. Aucun hébergement n’a été activé.

## Commandes depuis Etape-54

La synchronisation suivante ne calcule aucun nouveau résultat expérimental.

```powershell
& .\backend\.venv\Scripts\python.exe -B frontend\scripts\export_evaluation.py
Set-Location frontend
node --experimental-strip-types --test tests/evaluation.test.mjs
& .\node_modules\.bin\tsc.cmd --noEmit --incremental false
npm.cmd run build
node tests/evaluation-browser.mjs
```

Le test Edge lance et arrête son propre serveur local de production sur le port 3154. Pour une consultation manuelle après compilation, utiliser `npm.cmd run start` puis ouvrir `http://localhost:3000/#evaluation-lab`.
