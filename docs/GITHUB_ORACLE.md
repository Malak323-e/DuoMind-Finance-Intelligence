# Parcours accompagné · GitHub et Oracle Always Free

**État au 18 décembre 2026.** Le dépôt public [DuoMind-Finance-Intelligence](https://github.com/Malak323-e/DuoMind-Finance-Intelligence) existe. Le dépôt technique local possède déjà une branche main et un distant origin. Ne pas recréer le dépôt ou ajouter une deuxième origine.

## A · Identité et autorisation de publication

1. Connectez-vous sur [GitHub → Settings → Emails](https://github.com/settings/emails). Cochez **Keep my email addresses private** et, si disponible, **Block command line pushes that expose my email**. Copiez uniquement l’adresse masquée indiquée par GitHub, au [format noreply du compte](https://docs.github.com/en/account-and-profile/reference/email-addresses-reference).
2. Ouvrez PowerShell dans le dossier technique. Vérifiez que la racine affichée est bien DuoMind-Finance-Intelligence et que la branche est main. Configurez l’identité dans ce dépôt seulement.

```powershell
git rev-parse --show-toplevel
git branch --show-current
git remote get-url origin
$adresse = (Read-Host "Adresse noreply affichee sur GitHub").Trim()
if ($adresse -notmatch '^[0-9]+[+]Malak323-e@users[.]noreply[.]github[.]com$') { throw "Adresse masquee inattendue" }
git config --local user.name "Malak323-e"
git config --local user.email "$adresse"
git var GIT_AUTHOR_IDENT
git var GIT_COMMITTER_IDENT
python -B deploy/check_index.py
```

3. Contrôlez les deux identités localement. Ne communiquez ni adresse personnelle, ni mot de passe, ni jeton ou clé. Cette configuration ne publie rien. Autoriser explicitement le premier commit et le push public sur main seulement après examen de la liste et confirmation des droits.
4. Avant l’envoi, vérifier l’empreinte de la sélection approuvée, l’absence de modification inattendue et l’état distant. Utiliser le gestionnaire d’identifiants Git si GitHub demande une authentification. Ne jamais forcer le push. Après envoi, vérifier le commit de main et comparer le contenu distant au manifeste avant de passer à Oracle.

### Périmètre des droits

La [FAQ de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) confirme la libre réutilisation des dépôts publics EDGAR et du contenu produit par le gouvernement. Des exceptions existent, notamment les illustrations de stock du site. Les références et extraits issus des dépôts restent attribués. Cette indication ne confère aucun droit sur tous les logos, photos, dépendances ou éléments privés. Le [Copyright Office](https://www.copyright.gov/help/faq/faq-protect.html) distingue les faits de leur expression. La licence du code, les éventuels coauteurs et les règles du Master demandent confirmation du titulaire. Ne pas publier le contenu académique privé ni employer le sceau SEC pour suggérer un parrainage.

La sélection conserve les quatre campagnes, les données de démonstration de l’Evaluation Lab, les tableaux d’audit nécessaires et des captures. Le corpus complet est transmis par SSH, sans lien public. Le [plafond GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github) exclut notamment la base SQLite de 172 613 632 octets en Git ordinaire. Aucun service LFS requis.

## B · Création du compte Oracle par sa titulaire

1. Ouvrir [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/), lire les conditions applicables et choisir **Start for free** ou **Try Oracle Cloud Free Tier** selon la langue. S’arrêter avant toute saisie si les conditions de gratuité ont changé.
2. Renseigner soi-même son pays réel, son nom et son e-mail, puis vérifier le courriel. Choisir le profil personnel si approprié. Définir le mot de passe, le nom de compte cloud et l’authentification multifacteur dans le site officiel uniquement.
3. Examiner les régions d’origine avant de confirmer. Choisir une région proposée qui prend en charge Ampere A1 et convient à l’emplacement des utilisateurs. Le choix est durable. Une région affichée ne garantit pas de capacité disponible. En cas de doute, s’arrêter avant validation.
4. Oracle peut exiger adresse, téléphone et carte pour vérification et réserver temporairement un montant. Voir la [FAQ Oracle](https://www.oracle.com/cloud/free/faq/). Si aucune immobilisation temporaire n’est acceptable, s’arrêter avant la carte. Refuser toute souscription, conversion **Upgrade**, **Pay As You Go**, ressource payante ou solution dépendante de crédits d’essai.

## C · Vérifier l’éligibilité et la capacité sans créer de ressource

1. Dans [OCI Console](https://cloud.oracle.com/), choisir la région d’origine. Sous **Governance & Administration → Limits, Quotas and Usage**, sélectionner **Compute**, le compartiment prévu et le domaine de disponibilité. Rechercher les limites A1 CPU et mémoire. Contrôler la consommation déjà engagée, y compris le stockage bloc. L’intitulé exact dépend de la langue.
2. Ouvrir **Compute → Instances → Create instance**. Rester sur la prévisualisation. Nom proposé `duomind-01`. Dans **Placement**, noter le domaine de disponibilité. Dans **Image and shape → Change image**, chercher **Canonical Ubuntu 24.04 LTS** ARM64, image de plateforme sans licence payante. Dans **Change shape**, choisir **Ampere → VM.Standard.A1.Flex**, **2 OCPU**, **12 GB**, à la demande, sans réservation. Vérifier l’indication **Always Free eligible** et le coût. [Assistant Oracle](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm).
3. Prévoir un seul volume de démarrage de 50 Go, sans performance renforcée, volume supplémentaire, sauvegarde payante, équilibreur de charge, NAT, DNS payant ni service Marketplace. Conserver l’ensemble du compte sous les [limites Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm). Une VM 2/12 en continu pendant 31 jours utilise 1 488 heures OCPU et 8 928 Go-heures sur 1 500 et 9 000. Le stockage bloc inclut les volumes de démarrage dans les 200 Go. Les machines inactives peuvent être reprises.
4. Contrôler le réseau avant lancement. Prévoir un sous-réseau public IPv4, passerelle Internet et IP publique uniquement si gratuits. Ne pas enregistrer un assistant réseau qui crée des ressources à ce stade. Contrôler toutes les listes de sécurité et les NSG applicables. SSH TCP 22 doit être limité à votre adresse publique actuelle /32. Aucun port applicatif à ouvrir ici. Ne pas activer IPv6 dans cette procédure.
5. **Add SSH keys**. Préparer une clé dédiée ou utiliser **Generate a key pair for me**. Sauvegarder la clé privée localement hors du projet dans un emplacement protégé. Seule la clé publique peut être transmise à OCI. Ne jamais la confondre avec la clé privée.
6. **Ne pas cliquer sur Create à cette étape.** Vérifier le récapitulatif du coût total. Si une ligne est payante, incertaine ou offerte temporairement, arrêter. Si A1 est grisée, vérifier l’image et un autre domaine dans la même région. Ne pas passer à une forme payante.

Le quota disponible et la visibilité de la forme sont des indices. Seule une allocation autorisée et réussie établira la capacité réelle. En cas de message `Out of host capacity`, réessayer plus tard ou dans un autre domaine éligible de la région d’origine. Ne pas lancer de boucle automatique. Pour la prochaine décision, les seules informations utiles sont la disponibilité affichée, la mention Always Free et le coût estimé. Aucun justificatif personnel n’est nécessaire.

[Procédure Linux ultérieure](LINUX_ARM64.md) · [Bilan de l’étape](../BILAN_54.23.md)
