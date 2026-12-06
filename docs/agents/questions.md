# Équipe Questions (langage naturel → SQL sécurisé)

**Mission** : répondre vite à une question en français, sans jamais pouvoir écrire ni sortir de la vue autorisée.
**Fichiers** : `diagbase/nlsql/`. **Tests** : `tests/test_nlsql_*.py` (+ `tests/questions/`). **Spec** : §7.

## Où en est le code (reprise du 5 déc)
Fait : dictionnaire des valeurs, traduction, garde-fou sqlglot, exécution sous `diagbase_lecture` avec
`statement_timeout`, reformulation, complétude, mode expert, rejeu du SQL, export CSV/XLSX (formules
neutralisées).

## Prochaines tâches (à confirmer par le chef)
1. Endpoints JSON propres pour l'écran React (s'ils manquent), avec l'équipe Interface.
2. **Recherche en direct** (suggestions pendant la frappe) et retour de l'utilisateur sur une réponse
   (« juste / faux »), conservé pour améliorer le dictionnaire (horizon).
3. Signaux de complétude plus visibles (quels champs manquent, sur combien de lignes).

## Questions à poser à Alexandre
Questions types pour les tests d'acceptation.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 6 déc (issue #41, PR « retour juste/faux ») : retour par requête + enrichissement du dictionnaire.
  Décisions techniques (sans avis d'Alexandre, internes) : un retour par (requête, utilisateur), remplaçable ;
  un utilisateur peut proposer un **alias** (mot employé → valeur réelle d'une colonne du dictionnaire) avec son
  retour ; l'alias reste « propose » tant qu'un administrateur ne l'a pas validé, seuls les « valide » entrent
  dans le dictionnaire (clé `alias`, lue par l'IA via le prompt et par le mock pour `ville`). Aucun apprentissage
  automatique ; garde-fou SQL inchangé. Tables `retours_requetes` et `dictionnaire_alias` (migration 0005).
  API publique (`diagbase/nlsql/retours.py`, erreurs = `RetourError`, message en français) :
  `enregistrer_retour(session, requete_id, utilisateur, verdict, commentaire=None, *, alias_colonne=None,
  alias_terme=None, alias_valeur=None)` ; `statistiques_retours(session, derniers=10)` ; `lister_alias(session,
  statut="propose")` ; `decider_alias(session, alias_id, accepter, admin)`.
  Reste : endpoints + bouton côté Interface (retour = Lecteur, décision d'alias = Administrateur).
