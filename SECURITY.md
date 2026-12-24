# Sécurité

DiagBase est un projet de démonstration qui ne manipule que des données synthétiques. Si vous trouvez une faille
(contournement des rôles, injection SQL malgré le garde-fou, accès à un fichier hors du dossier prévu…), merci de
**ne pas ouvrir d'issue publique** : utilisez « Report a vulnerability » dans l'onglet *Security* du dépôt
(signalement privé GitHub). Une réponse est donnée dès que possible.

Points de conception utiles pour évaluer un signalement :

- les rôles (lecteur, relecteur, administrateur) sont vérifiés **côté serveur** ; un test échoue si une route n'en
  déclare pas ;
- par défaut, un visiteur sans compte a les droits d'un lecteur (choix de la spécification) ;
  `DIAGBASE_ACCES_ANONYME=false` ferme cet accès ;
- les questions en français sont traduites en un seul `SELECT` vérifié par `sqlglot` et exécuté par un rôle
  PostgreSQL en **lecture seule**, avec un délai maximal ;
- la clé qui signe les sessions est tirée au hasard au premier démarrage si `DIAGBASE_SECRET_KEY` est vide ; une
  valeur d'exemple publiée dans le dépôt n'est jamais utilisée.

## Dernier audit : 24 décembre 2026

Relecture du code, `bandit`, `pip-audit`, `npm audit` et recherche de secrets dans tout l'historique git. Chaque
faiblesse corrigée a son test (`tests/chef/test_securite.py`, `tests/interface/test_webhooks.py`).

| Faiblesse trouvée | Correction |
|---|---|
| La clé d'exemple, publique, signait les sessions si on ne la changeait pas | clé aléatoire créée au premier démarrage |
| Essais de mot de passe illimités | une minute d'attente après cinq échecs |
| Une session restait valable après un changement de mot de passe | les autres sessions se ferment |
| Un PDF à la page démesurée remplissait la mémoire | surface, nombre de pages et contenu décompressé limités |
| Le garde-fou SQL acceptait des fonctions pouvant saturer la base | liste de fonctions autorisées, pas de récursion |
| Un webhook pouvait viser une adresse interne si le DNS changeait entre la vérification et l'envoi | connexion à l'adresse vérifiée |
| L'export JSON de l'administration contenait les empreintes de mots de passe et les secrets des webhooks | secrets retirés |
| Conteneur lancé en administrateur et ouvert à tout le réseau | compte sans privilèges, port limité à l'ordinateur |

Limites connues : pas de HTTPS intégré (à placer derrière un proxy) ; le compteur d'échecs de connexion est en
mémoire, donc propre à chaque processus ; les comptes de démonstration existent sur toute installation ; Pillow est
signalé par CVE-2026-137940 (module `ImageMath`), sans correctif publié, mais DiagBase n'utilise pas ce module.
