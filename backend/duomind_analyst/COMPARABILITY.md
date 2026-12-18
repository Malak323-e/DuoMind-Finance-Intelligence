# Comparabilité des ratios

Les valeurs restent accessibles selon les règles existantes de qualité de leur source. Les classements, écarts et graphiques comparatifs NIM/CET1 sont bloqués si la comparabilité n'est pas démontrée, y compris entre exercices. Aucun profil n'est déduit automatiquement d'un libellé ou d'une unité.

Pour qu'une comparaison puisse être autorisée par le contrôle interne, chaque ligne du lecteur de ratios doit comporter un objet structuré `comparison_basis`, établi après revue documentaire. Il contient :

- `reviewed: true`, `ticker`, `metric` (`nim` ou `cet1`), `period` (`FY2025` par exemple), `scope: consolidated` et `period_basis: annual` ;
- `definition` et `methodology`, identifiants explicites et identiques pour les définitions réellement compatibles ;
- pour CET1, `approach` égal à `standardized` ou `advanced` ; pour NIM, `fte` égal à `fte` ou `non_fte` et `managed` égal à `managed` ou `reported` ;
- `source_document`, `source_sha256`, `source_location` et `evidence_excerpt`, correspondant à la source de la valeur.

Le lecteur vérifie que le document local existe dans le catalogue, que son SHA-256 correspond et que l'extrait apparaît dans son texte. Le moteur contrôle les entités, les dates et les champs de méthode, et renvoie sa décision ainsi que les éléments de preuve dans `comparability`. La présence d'un extrait et d'un indicateur de revue ne remplace pas une revue humaine de la signification financière ; la localisation et l'interprétation du passage doivent être examinées avant de renseigner le profil.

Les jeux actuels ne portent pas ces profils structurés revus : ils restent donc bloqués par défaut. Une éventuelle mise à jour des métadonnées doit conserver les sources, les réserves et les chiffres d'origine.
