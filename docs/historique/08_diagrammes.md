# Flux implémentés

```mermaid
flowchart LR
 U[Navigateur Next.js] --> A[API Assistant avec contexte structuré]
 U --> S[API Recherche SEC guidée]
 U --> X[API Analyst]
 A --> P[Planification et appel des outils par règles]
 P -->|ambiguïté| Q[Clarification]
 Q -->|nouvelle saisie| U
 P --> F[Analyst déterministe en Python]
 X --> F
 F --- B[Pièces iXBRL et instantanés SEC Company Facts]
 P --> R[Recherche SEC annuelle ou trimestrielle]
 S --> R
 R --- I[Index SQLite des pièces locales]
 R --> E[Extraits avec banque, période et provenance]
 E -->|mode documentaire| D[Restitution de passages sans LLM]
 E -->|mode agentique annuel admissible| J[Phrases indexées et identifiants]
 J -->|choix des identifiants| O[Ollama local]
 O --> T[Récupération exacte par positions]
 E -->|autres demandes agentiques prises en charge| O2[Ollama avec schéma Claim]
 T --> V[Vérification des preuves puis contrôle d’affichage]
 O2 --> V
 V -->|motif du rejet| G[Retour au modèle et au plus une révision]
 G --> O
 G --> O2
 V -->|preuve suffisante| H[Citations SEC affichables]
 V -->|preuve insuffisante| D
 F -->|appel Assistant| Y[Synthèse Python de l’Assistant]
 D -->|appel Assistant| Y
 H -->|appel Assistant| Y
 F -->|réponse API Analyst| U
 D -->|réponse Recherche SEC| U
 H -->|réponse Recherche SEC| U
 Y --> U
```

```mermaid
sequenceDiagram
 participant C as Client MCP
 participant M as Serveur stdio
 participant A as API locale
 C->>M: initialize puis tools/list
 M-->>C: noms et schémas
 C->>M: tools/call search_sec BAC 2025 Q5
 M-->>C: erreur de validation
 C->>M: tools/call search_sec BAC 2025 Q2
 M->>A: POST quarterly/search
 A-->>M: passages du dépôt ciblé
 M-->>C: résultat structuré
 C->>M: tools/call financial_metric JPM FY2025
 M->>A: POST analyst/ask
 A-->>M: valeur et preuve iXBRL
 M-->>C: résultat structuré
```

Le navigateur appelle directement FastAPI. Le client MCP de démonstration lance le serveur stdio et sélectionne lui-même ses outils de lecture. Le coordinateur de l’Assistant appelle les mêmes services en Python et rassemble leurs résultats sur les branches nécessaires à la question. [Architecture et garde-fous](03_architecture_agentique.md)
