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
