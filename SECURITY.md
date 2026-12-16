# Sécurité

DiagBase est un projet de démonstration qui ne manipule que des données synthétiques. Si vous trouvez une faille
(contournement des rôles, injection SQL malgré le garde-fou, accès à un fichier hors du dossier prévu…), merci de
**ne pas ouvrir d'issue publique** : utilisez « Report a vulnerability » dans l'onglet *Security* du dépôt
(signalement privé GitHub). Une réponse est donnée dès que possible.

Points de conception utiles pour évaluer un signalement :

- les rôles (lecteur, relecteur, administrateur) sont vérifiés **côté serveur** ; un test échoue si une route n'en
  déclare pas ;
- les questions en français sont traduites en un seul `SELECT` vérifié par `sqlglot` et exécuté par un rôle
  PostgreSQL en **lecture seule**, avec un délai maximal ;
- `DIAGBASE_SECRET_KEY` doit être changée en production (la valeur d'exemple est publique).
