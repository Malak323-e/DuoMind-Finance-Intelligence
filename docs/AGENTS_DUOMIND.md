# Du message aux preuves

Le navigateur envoie une question et, pour un suivi, le contexte explicite de la conversation. L’API FastAPI traite cette requête. La collaboration entre composants s’effectue au sein du programme Python. Le plan, les preuves et les verdicts circulent sous forme structurée.

```mermaid
flowchart TD
  A[Assistant et contexte explicite] --> P[Résolution et plan]
  P -->|ambigu| Q[Clarification]
  P --> T[Appels d’outils autorisés]
  T --> F[Analyst et données financières SEC]
  T --> D[Recherche SEC et filtres]
  D --> R[SQLite FTS et passages]
  R -->|documentaire| E[Extraits et références]
  R -->|agentique| L[AnalystAgent via Ollama]
  L --> V[Contrôles Python des affirmations et citations]
  V -->|rejet et tentative disponible| L
  V -->|échec ou modèle absent| X[Repli explicite ou aucune preuve]
  V -->|accepté| S[Réponse vérifiée selon les contrôles]
  F --> S
  E --> S
  F --> C[Constats financiers]
  C --> I[Rédaction financière optionnelle]
  I --> J[Validation et repli déterministe]
  J --> B[Interface et rapports]
  M[Client MCP local] -->|stdio| N[Deux outils de lecture]
  N -->|HTTP local| T
```

| Étape | Implémentation | Décision effective |
|---|---|---|
| Planning et contexte | `backend/duomind_assistant.py`, `resolve_question`, `make_plan`, `run` | Règles Python, contexte borné, choix des banques, périodes et outils. Clarification si nécessaire. |
| Function Calling | `_execute` dans le même module | Dispatch Python des arguments structurés vers Analyst, recherche trimestrielle ou recherche documentaire et agentique. Un appel de fonction dans la trace ne prouve pas qu’un LLM a choisi la fonction. |
| Recherche | `backend/duomind_research/agents.py`, `PlannerAgent` et `RetrievalAgent`, `quarterly_index.py` | Plan documentaire, recherche SQLite et classement déterministes. La recherche extractive peut aboutir seule. |
| Analyse documentaire | `grounded_pipeline.py`, `ResearchOrchestrator.answer` et `answer_from_evidence`, `StructuredAnalystAgent` et `StructuredOllamaClient` | Ollama intervient lorsque le chemin génératif est choisi et disponible. Sur les demandes compatibles, `citation_selection.py` fournit des phrases candidates. Python résout les identifiants et reprend le texte original. D’autres chemins utilisent une analyse structurée ou des faits de tableaux. |
| VerificationAgent et rétroaction externe | `grounded_pipeline.py`, `claim_guards.py`, `provenance.py` | Vérifications Python distinctes du modèle sur les preuves, citations, période, valeurs et unités selon le chemin. Une URL d’annexe absente exige une identité concordante. |
| Reflection et repli | Boucle d’essais de `ResearchOrchestrator` | Le motif et les détails du rejet guident une révision lorsque le budget le permet. Deux tentatives par défaut. En cas d’échec, retour signalé d’extraits ou d’une absence de preuve. Un repli ne compte jamais comme génération validée. |
| AI Financial Insights | `backend/duomind_insights/orchestrator.py`, `AIInsightsAgent`, `InsightValidator` et `InsightsOrchestrator` | Les calculs et les contrôles restent en Python. La rédaction assistée dépend de la configuration. Le profil de test public a conservé les commentaires déterministes. |
| MCP | `backend/duomind_mcp.py` et `backend/verify_mcp.py` | Serveur local stdio, outils `financial_metric` et `search_sec`. Les appels passent par l’API locale. Le navigateur utilise directement FastAPI. |
| Evaluation Lab | `frontend/lib/evaluation.ts` et `frontend/public/evaluation/` | Lecture des résultats enregistrés, sans appel aux modèles. |

## Vérification à la soutenance

1. Comparer JPM et BAC en 2025. Examiner plan, outil financier et accession. Une demande de suivi réutilise le contexte explicitement transmis.
2. Chercher un risque en mode documentaire et en mode agentique. Ouvrir [la trace des trois modes](../validation-54.22/journaux/modes.txt). La première tentative a suffi sur les essais génératifs enregistrés.
3. Pour montrer une correction après rejet, utiliser les traces historiques identifiées dans le Lab. La campagne v4 n’a nécessité aucune révision. Elle ne mesure donc pas le gain marginal de Reflection.
4. Pour MCP, démarrer l’API locale, créer un environnement Python séparé, y installer `backend/requirements-mcp.txt` et lancer `backend/verify_mcp.py` avec ce Python. [Exécution observée](../validation-54.22/journaux/mcp.txt).

Les diagrammes antérieurs du dossier `historique` sont des archives. Ils ne remplacent pas les traces d’exécution de la version courante.
