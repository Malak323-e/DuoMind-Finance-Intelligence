# Inventaire technique avant hébergement

16 décembre 2026 · Windows · budget 0 DH. Aucun abonnement, dépôt public ou déploiement. Les tailles sont des octets logiques non compressés, avec sous-ensembles imbriqués. Le [relevé](inventaire.json) est distinct de la taille d’une image Linux, qui n’a pas été construite.

| Élément | Octets mesurés | Rôle |
|---|---:|---|
| backend complet | 2 304 192 924 | Inclut données, caches et environnement |
| backend/.venv | 71 988 408 | Dépendances Python installées localement |
| backend/.cache | 2 057 373 934 | Contient des données indispensables au mode local |
| sec_filings_catalogue | 516 900 083 | 36 rapports 10-K et 6 annexes EX-13 |
| sec_filings_quarterly | 1 357 749 837 | 108 rapports 10-Q |
| sec_companyfacts | 48 188 438 | 6 instantanés XBRL |
| duomind_sec_research.sqlite3 | 172 613 632 | Index et extraits de recherche, hors journaux |
| frontend complet après captures | 1 602 058 451 | Inclut dépendances et profils de test |
| frontend/.browser-tests | 1 033 404 398 | Profils et téléchargements de test, à exclure |
| frontend/node_modules | 512 506 125 | Dépendances npm avec développement |
| frontend/.next | 51 952 275 | Build de production local |
| frontend/public | 3 359 698 | Inclut 2 551 044 octets du Lab |
| Environnement MCP séparé | 68 002 856 | SDK et environnement local de test |
| llama3.2:3b | 2 019 393 189 | Taille déclarée par le service Ollama local |

Les 150 HTML pèsent ensemble 1 874 649 920 octets. Avec les instantanés et SQLite, le sous-ensemble de données atteint 2 095 451 990 octets, avant référentiels, code et environnements. Avec le modèle, ce seul ensemble dépasse 4,11 Go. Ne pas sommer les lignes parentes et leurs sous-ensembles.

## Ressources observées

Machine de mesure équipée d’un Intel Core i9-14900HX, 24 cœurs, 32 processeurs logiques, 34 049 417 216 octets de RAM et d’une RTX 4070 Laptop. Les [échantillons](ressources.jsonl) contiennent l’horodatage système, puis pour chaque processus API et Next les octets résidents, secondes CPU cumulées et pic de mémoire résidente Windows, puis le total résident CPU des processus Ollama. La mesure du modèle chargé provient séparément de l’API locale Ollama.

- FastAPI avec un seul processus de service atteint 546 430 976 octets, soit 521,1 Mio. Le frontend Next atteint 86 876 160 octets, soit 82,9 Mio. Aux derniers échantillons, environ 59,6 s CPU pour le serveur API et 1,8 s pour Next. Ces durées cumulées dépendent des requêtes, attentes et caches.
- Ollama indique 3 118 863 482 octets résidents en mémoire GPU, avec contexte 8 192. L’inférence CPU seule et la concurrence Internet n’ont pas été mesurées. La capacité minimale en vCPU, RAM et débit ne peut pas être déduite de cette machine. Le pic Windows ne prédit pas exactement le pic Linux.
- Groq reste un fournisseur de rédaction optionnel. Son quota et sa disponibilité ne sont pas validés. Le mode déterministe et l’extraction documentaire restent fonctionnels sans fournisseur. La sélection assistée par Ollama requiert le modèle joignable côté serveur. Le navigateur d’un visiteur ne doit pas dépendre du poste de développement.

## Fichiers de fonctionnement

Conserver le point d’entrée backend/main.py, les modules Python importés par les routes, duomind_analyst, duomind_research, duomind_insights, les modules de collecte locale et de comparaison, requirements.txt et les dépendances verrouillées. Conserver les catalogues de dépôts, les fichiers de couverture, de provenance et de contrôle des ratios, quarterly_collection_progress.json, les instantanés et originaux associés ainsi que l’index. Le modèle de configuration reste un exemple sans secret. Le caractère indispensable de chaque fichier auxiliaire n’a pas été testé par suppression.

Côté Next, conserver app, components, lib, public, les configurations TypeScript et Next, package.json et package-lock.json. Les ressources de l’Evaluation Lab sont déjà préparées. Les scripts d’export et les tests servent à la reproductibilité. Les placer hors du runtime lorsque possible. Le serveur MCP et son client de vérification restent séparés et privés.

Exclure de la publication brute et de l’image de production les profils Edge, instantanés de validation, preuves et journaux, environnements locaux, secrets, node_modules préinstallé, .next issu du poste, caches Python, résultats de test, archives, dossiers de travail, anciennes copies, historique d’audits et fichiers SQLite temporaires. Reconstituer les dépendances sur la cible. Ne pas exclure aveuglément backend/.cache. Les autres sous-dossiers sec_filings, sec_submissions et duomind_xbrl nécessitent une vérification de dépendances avant réduction.

## Compatibilité à coût nul

- [GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github) bloque les fichiers de plus de 100 Mio en Git ordinaire. SQLite dépasse ce seuil. Séparer le code des données volumineuses, assurer les empreintes et la restauration du corpus sur la cible.
- Le build Next produit une page principale pré-rendue. [Vercel Hobby](https://vercel.com/docs/plans/hobby) est une piste pour un usage personnel non commercial sous conditions du plan. Il reste à valider la cible et le routage HTTPS. Le build actuel n’a pas été exporté pour GitHub Pages. Une publication statique seule ne fournirait pas les routes FastAPI.
- [Render gratuit](https://render.com/docs/compute-plans) annonce 0,1 CPU et 512 Mo. Le pic constaté impose un risque de dépassement avant même Ollama. La [mise en veille et le stockage éphémère](https://render.com/docs/free) imposent aussi une stratégie de restauration de l’index et des fichiers. Ne pas compter sur des écritures locales persistantes.
- [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) distingue les espaces statiques gratuits de la création de nouveaux espaces de calcul Docker ou Gradio. Les conditions d’accès à la création s’appliquent même lorsque CPU Basic n’a pas de tarif horaire. Aucune éligibilité particulière du compte n’est établie.

La piste d’un frontend gratuit est plausible. Aucune solution publique complète et durable à 0 DH n’a été démontrée. Les conditions des fournisseurs devront être reconfirmées avant toute décision.
