# Étape 54.23 · Préparation GitHub et Oracle Always Free

**18 décembre 2026 · 0 DH engagé.** Le [dépôt public](https://github.com/Malak323-e/DuoMind-Finance-Intelligence) existe. L’URL HTTPS de lecture et d’écriture de `origin` correspond à ce dépôt. Branche locale `main`, zéro commit local et aucune référence annoncée par `git ls-remote --refs origin`. Aucune publication ni création de ressource Oracle effectuée.

## Sélection avant le premier commit

385 fichiers préparés dans le dépôt technique. Le détail des 384 fichiers autres que le manifeste lui-même est fourni dans [GIT-SHA256SUMS.txt](validation-54.23/GIT-SHA256SUMS.txt).

| Groupe | Fichiers |
|---|---:|
| Backend et tests | 159 |
| Frontend, tests et Evaluation Lab | 73 |
| Protocoles et preuves expérimentales | 110 |
| Préparation du déploiement | 11 |
| Documentation | 9 |
| Scripts | 4 |
| Validation 54.22 et 54.23 | 8 |
| Manifeste du corpus | 1 |
| Racine du projet | 10 |

Les cinq SVG du modèle de démarrage et le favicon Next.js sont conservés localement et retirés de l’index public. Aucun changement du code applicatif ou des résultats. Les dix captures ont fait l’objet d’un contrôle de métadonnées et de reconnaissance locale de texte. Aucun motif sensible relevé dans ces contrôles. L’index est disjoint des 241 chemins du corpus. Les extraits documentaires référencés du Lab et les tables de contrôle demeurent inclus.

## Décision et parcours

- [Configurer l’identité locale et vérifier le compte Oracle](docs/GITHUB_ORACLE.md). L’identité Git reste à configurer au moment du contrôle. Employer le pseudonyme du compte et son adresse GitHub masquée.
- [Transfert SSH, installation native, mesure sur ARM et HTTPS](docs/LINUX_ARM64.md). La publication et l’allocation de ressources demandent une autorisation distincte.
- [Manifeste Git des fichiers sélectionnés](validation-54.23/GIT-SHA256SUMS.txt). La commande `python -B deploy/check_index.py` contrôle le contenu exact de l’index, indépendamment des fichiers privés du poste. La liste exclut sa propre empreinte.

## Dépôt et confidentialité

Le répertoire héritait du dépôt de son parent. Une initialisation indépendante de Git, branche `main`, isole la préparation du projet. Aucun historique du parent n’a été repris. La sélection comprend le code, les tests, les instructions, la configuration Docker inchangée, des captures et preuves ciblées, les quatre protocoles et les données du Lab. Les seuls fichiers déjà présents de 54.22 modifiés pour le dépôt sont le README et le filtre Git. Leurs versions antérieures et le manifeste de 54.22 sont conservés dans `academique/reference-54.22`. Le manifeste académique courant est régénéré séparément. Aucun code applicatif, calcul, résultat expérimental, rapport ou diaporama modifié.

Le filtre Git et le contrôle des fichiers préparés excluent notamment `academique`, les environnements et clés, la base SQLite, les instantanés et originaux SEC, les caches, les archives privées, les fichiers générés sur l’hôte et les relevés de performances. Aucune donnée personnelle du poste ni clé reconnue dans la sélection examinée. Les adresses de test sous `local.invalid` et `university.edu` ont été identifiées comme exemples par le contexte des tests. Les exemples d’environnement n’incluent aucune valeur de clé. Contrôle ciblé des chemins et motifs, sans garantie exhaustive ni examen de l’identité d’un futur auteur Git. Avant le commit, utiliser une adresse GitHub noreply.

La [SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) confirme la réutilisation des dépôts EDGAR publics. Les contenus externes tels que les photos de stock ne sont pas couverts systématiquement. Les extraits de recherche restent rattachés à leurs publications. Le corpus brut reste privé. Avant ouverture, vérifier séparément les droits sur le code, les composants tiers et les obligations universitaires. Aucune licence choisie à la place de l’autrice.

## Corpus et sauvegarde expérimentale

- 241 fichiers pour 2 127 834 886 octets, dont SQLite 172 613 632 octets. L’archive privée `academique/duomind-private.zip` contient uniquement ces fichiers, sans clé. Taille 220 049 366 octets. SHA-256 `efd19a09c94e1262742937a8f940691a62591ad48fd2f7687b4afb69446fe995`.
- Compression sur Windows, puis restauration intégrale sur Ubuntu 24.04.4 x86-64 sous WSL dans un emplacement indépendant. Les 241 contenus extraits concordent avec le manifeste. SQLite 3.45.1 a retourné `ok` sur `integrity_check` en lecture seule. La recherche FTS de `liquidity` a retrouvé 3 452 lignes dans `chunks_fts`. Ce constat vérifie la fonctionnalité de l’index sans évaluer la pertinence. Aucun transfert vers Internet effectué.
- La première sélection technique ne contenait que 33/37 sources de référence et 43/45 entrées historiques. La livraison académique séparée a ensuite retrouvé les six éléments avec les empreintes attendues. Ses contrôles ont confirmé 37/37, 45/45 et 93/93 pour le manifeste V4. Les témoins SQLite et les sauvegardes de reproduction restent privés. Aucun benchmark relancé.
- Le contrôle automatique a refusé le nettoyage récursif de `.validation-temp`. Cet espace de travail local d’environ 2,20 Go contient la restauration de test, les outils de vérification et un certificat et une clé TLS éphémères de test. Ne pas les réutiliser et ne pas expédier le répertoire de travail brut. Ce dossier, le répertoire Git interne et les archives de travail n’appartiennent pas à la sélection Git. Le colis de transfert vérifié ne comprend que les données du manifeste.

## Vérifications techniques

| Contrôle | Résultat réel |
|---|---|
| Python, FastAPI et MCP | Résolution sans compilation via uv 0.13.17 pour CPython 3.12, `aarch64-unknown-linux-gnu`, [36 dépendances avec les tests](validation-54.23/arm64-requirements-test.txt) et [29 pour MCP isolé](validation-54.23/arm64-requirements-mcp.txt). Une première simulation pip avec marqueurs Windows demandait pywin32 pour MCP. La résolution avec la plateforme Linux cible corrige cette limite de simulation. Aucune installation réelle ARM. |
| Node 22, Next.js 16.4.6 | [Distribution ARM64 officielle](https://nodejs.org/en/download/archive/v22.22.0). Six paquets natifs du verrou npm téléchargés et vérifiés en SHA-512, dont SWC, Sharp et Tailwind. [Détail](validation-54.23/npm-arm64.json). La récupération directe de l’archive Node 22 courante n’a pas abouti ici. Son empreinte devra être contrôlée sur la VM. Aucune compilation ARM revendiquée. |
| Tests de préparation | `python3 deploy/test_preflight.py` sous Ubuntu x86-64, 7/7 réussis. Empreinte du ZIP, entrée altérée, traversée de répertoire, refus d’écrasement, calcul du débit, refus x86 et repli simulé jamais validé comme génération. |
| Bash | `bash -n` et ShellCheck 0.9.0 réussis pour les deux scripts. Refus x86 du script d’installation et du test ARM vérifié. Pare-feu exécuté en aperçu uniquement. |
| Nginx | `nginx -t` réussi avec Nginx 1.24, copie des modèles, nom de test, certificat éphémère et écoute locale de test 18080/18443. Les premiers essais ont signalé un chemin temporaire non accessible et des ports 80/443 privilégiés. Aucun démarrage public, certificat de production ou test de renouvellement. |
| systemd | La première vérification a détecté les chemins d’exécutables absents sur WSL. Vérification syntaxique réussie sur copies avec exécutables substitués. Les services n’ont pas démarré. Installer avec permissions 0644 et contrôler les chemins réels sur Ubuntu ARM. |
| Git | Liste de fichiers, taille, motifs sensibles, présence d’exemples, séparation du corpus et comparaison des fichiers hérités avec 54.22. Aucun diff sur le code applicatif et les résultats historiques sélectionnés. |

## Architecture préparée

`deploy/private_corpus.py` assure le transfert privé contrôlé. `deploy/prepare.sh` prépare l’installation native en utilisateur duomind. Les unités `duomind-api.service` et `duomind-web.service` lient FastAPI et Next à la boucle locale. `ollama-local.conf` garde Ollama local et limite le chargement. MCP reste en stdio. `http.nginx`, `https.nginx` et `firewall.sh` préparent le proxy et le filtrage. Les ports internes ne doivent jamais être autorisés par OCI. Respecter les [règles essentielles des images Ubuntu Oracle](https://docs.oracle.com/en-us/iaas/Content/Compute/References/images.htm). L’accès web doit rester fermé jusqu’à la vérification du domaine, de TLS et des contrôles internes.

Les agents, la planification, le Function Calling, la vérification externe, la Reflection, le repli, la mémoire, les exports et le Lab sont conservés. La configuration serveur garde la rédaction financière déterministe par défaut et la voie documentaire agentique Ollama. Aucun changement de fournisseur. [Ollama ARM64](https://docs.ollama.com/linux) est distribué pour Linux. `deploy/measure_arm.py` mesure un premier chargement, deux passages chauds et un essai de l’API agentique. La vérification de la mémoire vidéo et la lecture des traces évitent de présenter un repli comme une génération réussie. Aucune mesure de débit ARM disponible à ce stade.

## Conditions de poursuite à 0 DH

L’[offre Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) permet théoriquement 2 OCPU, 12 Go et un disque de 50 Go dans les enveloppes mensuelles d’un compte sans autre utilisation. Capacité réelle et éligibilité restent à confirmer par la titulaire. La [vérification de carte Oracle](https://www.oracle.com/cloud/free/faq/) peut entraîner une immobilisation temporaire. La [région d’origine](https://docs.oracle.com/en-us/iaas/Content/Identity/regions/managingregions.htm) est irréversible après attribution. Refuser tout coût et toute conversion Pay As You Go.

[DuckDNS](https://www.duckdns.org/) avec [Let’s Encrypt](https://letsencrypt.org/getting-started/) offre une piste gratuite avec sous-domaine maintenu et renouvellement automatisé. Sa continuité dépend du compte, de l’IP, du DNS et de la disponibilité de la VM. Ne pas créer un QR avant validation. Si le CPU ne tient pas les délais, préserver la solution locale. L’éventuelle adaptation à [Groq Free Tier](https://console.groq.com/docs/rate-limits) dépend des quotas, de l’accord de transfert et de nouveaux contrôles. Une démonstration temporaire sur un poste déjà disponible est une autre option. Aucune alternative activée.

**Prochaine intervention.** Confirmer les droits de publication du code et des captures, vérifier l’identité Git et autoriser explicitement le premier commit et le push public. Aucune licence de code ajoutée. Sans licence, les droits ordinaires restent applicables sous réserve des [conditions de visibilité et de fork de GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository). La mise en ligne Oracle attend la vérification du dépôt publié. Le dossier académique restera séparé et sera synchronisé après validation du déploiement, avec les liens et empreintes définitifs.
