# DuoMind Finance Intelligence

Projet de Master d’Excellence en Intelligence Artificielle · IA agentique · version locale 54.22 · préparation 54.23

DuoMind relie les données financières de six banques américaines aux publications SEC EDGAR. Le tableau de bord compare les exercices 2020–2025 et les périodes trimestrielles disponibles. L’assistant expose les outils appelés, les sources utilisées et les limites de chaque réponse. L’interface française et anglaise propose une vue standard et une vue experte.

![Accueil avec dates du corpus](validation-54.22/captures/fr-overview.png)

## Quelle version utiliser ?

**Livraison académique** · Le corpus est déjà fourni. Suivre le démarrage Windows.

**Clone Git** · Le dépôt inclut code, tests et résultats expérimentaux, y compris des extraits attribués, sans les 2,128 Go du corpus. Vérifier les fichiers avec `python deploy/check_index.py`. Restaurer le corpus privé à partir d’une copie autorisée avant l’installation et vérifier `python scripts/corpus.py`. Le clone seul ne fournit pas une instance opérationnelle. Aucun miroir ni déploiement public n’est annoncé.

[Préparation GitHub et Oracle](docs/GITHUB_ORACLE.md) · [Instructions Linux ARM64](docs/LINUX_ARM64.md) · [Bilan 54.23](BILAN_54.23.md)

## Démarrage Windows

Utiliser le dossier complet, décompressé sur un disque local accessible en écriture, idéalement dans un chemin court. Conserver les dossiers masqués, notamment `backend/.cache`. Prévoir Python 3.12 64 bits avec `py` ou `python` dans le PATH, Node.js 22 avec npm, un navigateur et Internet pour installer les dépendances. Aucun éditeur de code n’est requis. Réserver par prudence 10 Go libres pour l’installation, les téléchargements et le modèle, au-delà du dossier fourni. Cette marge est indicative.

1. Ouvrir PowerShell dans ce dossier. Pour la livraison académique complète, vérifier avec `py -3.12 scripts\verify_release.py`, ou `python scripts\verify_release.py` avec Python 3.12. Si le corpus manque après récupération du seul code, suivre la section suivante.
2. Double-cliquer sur `INSTALL.bat`. Il vérifie les données, crée `backend/.venv`, installe les versions Python fixées, exécute `pip check`, `npm ci` et la compilation Next.js.
3. Pour une synthèse documentaire agentique locale, installer [Ollama](https://ollama.com/download/windows), démarrer l’application et exécuter `ollama pull llama3.2:3b` puis `ollama list`. Le modèle est séparé de la livraison.
4. Double-cliquer sur `START.bat`. Le lanceur vérifie le corpus, attend FastAPI sur 127.0.0.1:8000 et Next.js sur 127.0.0.1:3000, puis ouvre [DuoMind](http://localhost:3000). Laisser la fenêtre ouverte. Ctrl+C arrête les deux services enfants. Ollama reste géré séparément.
5. En cas d’erreur, lire le dernier message dans la console. Vérifier les ports libres, le PATH et [la santé de l’API](http://127.0.0.1:8000/api/health). Si une empreinte diffère, conserver le fichier en cause à part et restaurer la copie de référence. Ne jamais recalculer le manifeste pour masquer l’écart.

## Données et configuration

La livraison académique contient le corpus. Git exclut les 240 fichiers SEC du cache et la base SQLite. Pour restaurer une copie de code seule, recopier les quatre répertoires de `backend/.cache` et `backend/data/duomind_sec_research.sqlite3` aux mêmes emplacements depuis la livraison vérifiée. Une autre voie consiste à utiliser `python scripts/corpus.py --fetch` avec un miroir HTTPS autorisé et `DUOMIND_CORPUS_BASE`. Aucun miroir n’est publié. [Procédure et limites](docs/DEPLOIEMENT.md).

Le profil local par défaut utilise le corpus figé, sans identifiant SEC ni requête de rafraîchissement. Le dernier dépôt observé pour chaque banque est visible dans Accueil. Garder les variables cloud hors du lancement local. Pour personnaliser, utiliser les variables du processus serveur et consulter `backend/.env.example`. Ne placer aucune clé dans le navigateur ou sous `NEXT_PUBLIC_`. Groq est facultatif pour la rédaction financière. Sans clé, consulter les calculs et les commentaires déterministes identifiés. Sans Ollama, la recherche extractive reste accessible et le mode agentique signale ses limites.

## Parcours conseillé

- Explorer JPM, comparer JPM et BAC sur 2025, puis sélectionner le deuxième trimestre. Examiner unité, date, statut et lien SEC avant de comparer. Les ratios publiés ou calculés peuvent avoir des définitions incompatibles.
- Dans l’Assistant, essayer « Compare les actifs de JPM et BAC en 2025 », puis « Analyse cette banque » dans une nouvelle conversation. Examiner le plan et les traces.
- Dans Recherche SEC, demander « Liquidity risk for Wells Fargo in 2025 ». Ouvrir le dépôt et le passage intégral. Comparer les modes documentaire et agentique en tenant compte du statut réel.
- Examiner les risques, exporter un PDF ou un tableur et ouvrir Qualité et évaluation. Les résultats historiques restent consultables sans modèle. Le guide et le glossaire précisent les définitions.

![Evaluation Lab](validation-54.22/captures/fr-evaluation-lab.png)

## Repères de validation

La [campagne v4 archivée](preuves-etape54/stage54-v4-final/) couvre 50 questions et 80 exécutions. Les 70 exécutions évaluables ont satisfait les critères automatiques. Dix réponses LLM seul sont hors notation. Les 130 citations contrôlées ont été authentifiées dans ce protocole. Ces mesures ne certifient ni la pertinence sémantique générale ni les performances d’un autre modèle. Les cinq questions inédites du pilote ont donné huit succès et deux replis sur dix essais.

- [Architecture et rôles des agents](docs/AGENTS_DUOMIND.md)
- [Préparation technique et limites](BILAN_54.23.md)
- [Empreintes de la sélection Git](validation-54.23/GIT-SHA256SUMS.txt)
- [Captures représentatives](validation-54.22/captures/) et [résultats enregistrés](preuves-etape54/)

Dans la livraison privée, le dossier `academique` réserve les emplacements du rapport, du diaporama et du futur lien. Aucune adresse publique n’a encore été attribuée. Le projet sert à l’étude académique de données historiques.
