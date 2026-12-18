# Procédure Linux ARM64 pour une VM autorisée

Ces instructions restent en attente d’autorisation. Elles visent une VM Ubuntu 24.04 ARM64 neuve, dédiée à DuoMind, accessible en SSH. Aucun service n’a été déployé. Vérifier les coûts, le propriétaire du code et la disponibilité avant [la création de la VM](GITHUB_ORACLE.md). Conserver Docker comme option séparée. Sur cette cible, l’API et Ollama doivent partager la boucle locale.

## 1. Transfert direct

Sur Windows, garder la clé SSH hors du projet. Remplacer les paramètres. Vérifier l’empreinte de la clé d’hôte par un canal OCI fiable avant d’accepter la première connexion. Ne jamais contourner cet avertissement. SCP transfère directement le corpus sans service de stockage supplémentaire.

```powershell
$Cle = Read-Host "Chemin local de la cle SSH"
$Serveur = Read-Host "Adresse IPv4 de la VM"
Get-FileHash -Algorithm SHA256 -LiteralPath .\academique\duomind-private.zip
ssh -i $Cle "ubuntu@$Serveur" "umask 077 && mkdir -p ~/duomind-import && chmod 700 ~/duomind-import"
scp -i $Cle .\academique\duomind-private.zip "ubuntu@${Serveur}:duomind-import/corpus.zip"
ssh -i $Cle "ubuntu@$Serveur"
```

L’archive privée de cette étape pèse 220 049 366 octets. Son SHA-256 est `efd19a09c94e1262742937a8f940691a62591ad48fd2f7687b4afb69446fe995`. Pour une nouvelle archive, utiliser `python deploy/private_corpus.py pack academique/autre-nom.zip` vers un fichier inexistant et conserver la nouvelle empreinte séparément. La valeur attendue doit provenir du poste source. Ne pas recopier la somme calculée par le serveur comme référence.

## 2. Préparer la machine et vérifier le code

Conserver les ports publics 80 et 443 fermés chez OCI pendant l’installation. Ne pas exposer les ports internes. Vérifier d’abord `uname -m`, qui doit afficher `aarch64`. Sur cette machine neuve uniquement, préparer les outils suivants.

```bash
sudo apt update
sudo apt install git ca-certificates curl xz-utils zstd python3.12 python3.12-venv nginx certbot
sudo systemctl stop nginx
sudo useradd --system --user-group --create-home --home-dir /var/lib/duomind --shell /usr/sbin/nologin duomind
sudo install -d -o duomind -g duomind -m 0750 /opt/duomind
sudo -u duomind -H git clone --depth 1 https://github.com/COMPTE/DuoMind-Finance-Intelligence.git /opt/duomind
cd /opt/duomind
sudo -u duomind -H git rev-parse HEAD
sudo -u duomind -H python3 deploy/check_index.py
```

Cette variante suppose le dépôt déjà publié sur autorisation. Pour un dépôt privé, transférer par SCP un export Git du commit vérifié avec son empreinte. Ne pas stocker un jeton dans l’URL. Comparer le commit à celui approuvé sur le poste local. La commande de contrôle de l’index demande un vrai clone Git. Dans un export sans Git, exécuter `sha256sum -c validation-54.23/GIT-SHA256SUMS.txt` et vérifier séparément l’empreinte de ce manifeste. Ne pas transférer tout le dossier académique.

## 3. Versions et données

Utiliser le [binaire Linux ARM64 officiel de Node 22](https://nodejs.org/dist/latest-v22.x/). Le script de préparation attend `/usr/local/bin/node`. Vérifier les [signatures de publication Node](https://github.com/nodejs/node#verifying-binaries) avant installation privilégiée. Exemple de téléchargement et de contrôle d’intégrité à exécuter sur une VM neuve.

```bash
cd ~/duomind-import
base=https://nodejs.org/dist/latest-v22.x
curl -fsSLO "$base/SHASUMS256.txt"
archive=$(awk '/linux-arm64.tar.xz$/ {print $2}' SHASUMS256.txt)
test -n "$archive" && curl -fsSLO "$base/$archive"
grep -F "  $archive" SHASUMS256.txt | sha256sum -c -
```

Arrêter à la moindre erreur. Après vérification, installer Node dans un répertoire dédié et créer les liens seulement s’ils n’existent pas.

```bash
sudo install -d /opt/node22
sudo tar -xJf "$archive" -C /opt/node22 --strip-components=1
sudo ln -s /opt/node22/bin/node /usr/local/bin/node
sudo ln -s /opt/node22/bin/npm /usr/local/bin/npm
node -p 'process.version + " " + process.arch'
sudo install -o duomind -g duomind -m 0600 corpus.zip /var/lib/duomind/corpus.zip
cd /opt/duomind
sudo -u duomind -H python3 deploy/private_corpus.py restore /var/lib/duomind/corpus.zip efd19a09c94e1262742937a8f940691a62591ad48fd2f7687b4afb69446fe995
sudo -u duomind -H python3 scripts/corpus.py
```

Installer [Ollama Linux ARM64](https://docs.ollama.com/linux) depuis la distribution officielle avec son service systemd. Examiner le script officiel avant toute exécution privilégiée. Ne jamais écouter sur une adresse publique. Le fichier fourni impose la boucle locale et limite les chargements simultanés.

```bash
sudo install -D -m 0644 deploy/ollama-local.conf /etc/systemd/system/ollama.service.d/duomind.conf
sudo systemctl daemon-reload
sudo systemctl restart ollama
ollama pull llama3.2:3b
ollama list
```

## 4. Adresse gratuite et installation privée

[DuckDNS](https://www.duckdns.org/) propose un sous-domaine gratuit. Après autorisation de connexion via un fournisseur d’identité, saisir un nom libre, cliquer sur **add domain**, renseigner l’IPv4 publique de la VM et choisir **update ip**. Ne jamais communiquer le jeton DuckDNS. La procédure manuelle évite de l’installer. Choisir au moins deux caractères minuscules, sans tiret initial ou final. Vérifier la résolution avec `getent ahostsv4`. L’adresse reste valable tant que le sous-domaine et le compte sont conservés et que le DNS pointe sur l’IP actuelle. Après changement d’IP, mettre à jour le DNS. Aucune garantie de permanence.

```bash
cd /opt/duomind
DOMAIN=nom-choisi.duckdns.org
sudo -u duomind -H bash deploy/prepare.sh "$DOMAIN"
sudo install -D -m 0644 deploy/origin.env /etc/duomind/origin.env
sudo install -m 0644 deploy/duomind-*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now duomind-api duomind-web
sudo systemctl status duomind-api duomind-web ollama --no-pager
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS -o /dev/null http://127.0.0.1:3000/
sudo ss -lntp
sudo -u duomind -H .venv-mcp/bin/python backend/verify_mcp.py
```

Le build renseigne une origine HTTPS unique. Tout changement de nom demande une nouvelle compilation et le renouvellement de la configuration de proxy. FastAPI, Next et Ollama doivent écouter sur 127.0.0.1. MCP utilise stdio. L’API vérifie à nouveau le manifeste au démarrage. Les analyses Groq optionnelles restent désactivées pour cette configuration à 0 DH. La recherche agentique utilise toujours Ollama.

## 5. Mesurer avant publication

Attendre que `ollama ps` soit vide. Sans autre charge sur la VM, depuis `/opt/duomind` exécuter `sudo -u duomind -H python3 deploy/measure_arm.py`. Le script refuse une autre architecture. Il vérifie le nom et l’empreinte du modèle disponible, mesure un premier chargement et deux appels à chaud avec `num_gpu=0` et observe `size_vram`. La mémoire disque du système peut demeurer chaude. Les durées Ollama sont en nanosecondes et les durées murales en secondes. Le débit est calculé avec `eval_count` et `eval_duration`. [API generate](https://docs.ollama.com/api/generate) · [Modèles chargés](https://docs.ollama.com/api/ps).

Le dernier appel passe par `/api/research/agents/ask` sur une question de liquidité. Le fichier `measurements/arm-*.jsonl` conserve statut, nombre de sources et traces sans contenu des passages. Vérifier le statut des contrôles et les éventuelles révisions. Les trois mesures brutes ne garantissent pas de respecter le délai documentaire de 18 secondes par tentative. Un repli ou un délai dépassé n’est pas une réussite. Mesurer aussi le pic mémoire avec `systemctl show -p MemoryPeak duomind-api duomind-web ollama`. Si les résultats sont insuffisants, garder la démonstration locale. Un autre modèle, une adaptation Groq ou un accès temporaire au poste nécessiteraient une décision et des mesures séparées.

## 6. HTTPS et pare-feu après accord distinct d’exposition

1. Vérifier l’absence d’ouverture IPv6 et les listes OCI cumulées. SSH uniquement depuis l’adresse de gestion /32. TCP 80 pour ACME et redirection, TCP 443 pour l’application. Aucun port 3000, 8000, 7860 ou 11434 accessible directement. Conserver une session SSH de secours. [Oracle déconseille UFW sur ces images](https://docs.oracle.com/en-us/iaas/Content/Compute/References/images.htm). Préserver les règles essentielles de stockage et de métadonnées.
2. Inspecter `bash deploy/firewall.sh` en aperçu. Exécuter `sudo bash deploy/firewall.sh --apply` uniquement sur la VM prévue. Il complète les règles INPUT IPv4 sans vider les chaînes, sans modifier SSH et sans persister les changements. Tester une seconde connexion puis enregistrer avec `sudo netfilter-persistent save` si ce mécanisme est installé. Vérifier après redémarrage. En l’absence de mécanisme de persistance, résoudre ce point avant de continuer.
3. Sur une installation Nginx neuve, vérifier `sudo nginx -T`. Désactiver le site de démonstration par déplacement du seul lien par défaut dans un dossier de sauvegarde hors de la configuration chargée. Ne pas remplacer une configuration préexistante. Le serveur HTTP fourni ne sert que le challenge ACME et la redirection. Ouvrir d’abord TCP 80 chez OCI. Les commandes suivantes nécessitent un nom déjà résolu. Certbot demandera l’accord de la titulaire sur les conditions de l’autorité.

```bash
sudo install -d /var/www/duomind-acme
sudo install -m 0644 deploy/http.conf /etc/nginx/conf.d/duomind-http.conf
sudo nginx -t && sudo systemctl start nginx
sudo certbot certonly --webroot -w /var/www/duomind-acme -d "$DOMAIN"
sudo install -m 0644 deploy/https.conf /etc/nginx/conf.d/duomind-https.conf
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl enable --now certbot.timer
sudo certbot renew --dry-run
```

4. Configurer le rechargement Nginx après renouvellement dans `/etc/letsencrypt/renewal-hooks/deploy/` avec un script exécutable contenant `#!/bin/sh` puis `nginx -t && systemctl reload nginx`. [Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates) et [Let’s Encrypt](https://letsencrypt.org/getting-started/). Ouvrir TCP 443 chez OCI uniquement après succès. Contrôler la chaîne TLS, la redirection, les deux langues, la recherche et les exports depuis un poste externe autorisé. Vérifier les refus de `/docs`, `/api/mcp` et `/api/tags`.
5. La limite Nginx par adresse s’ajoute aux limites du processus API, qui partage le quota derrière le proxy. Ne pas se fier aux en-têtes d’IP fournis par un client. En cas d’anomalie, refermer les entrées web OCI puis arrêter Nginx en conservant SSH. Aucun QR à diffuser avant la validation sur téléphone et ordinateur.
