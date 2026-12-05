# Équipe Questions (langage naturel → SQL sécurisé)

**Mission** : répondre en 30 secondes à une question en français, sans jamais pouvoir écrire ni sortir de la
vue autorisée.
**Dossiers** : `diagbase/nlsql/`. Tests : `tests/questions/`.
**Spec** : §7.

## À faire (par priorité)
1. `SqlGuard` (sqlglot) : une seule instruction, `SELECT` uniquement, sur `ALLOWED_QUERY_VIEW` uniquement,
   pas de fonctions dangereuses, `LIMIT` imposé (`MAX_QUERY_ROWS`), refus **expliqué**. Batterie de tests
   d'attaque (injections, CTE, sous-requêtes vers d'autres tables, commentaires, `;`).
2. Exécution par le rôle PostgreSQL en lecture seule avec `statement_timeout` (fourni par l'équipe Données).
3. `QuestionAnswerer` : prompt = schéma de la vue + dictionnaire des valeurs réelles (types, villes, classes) ;
   reformulation de ce qui a été compris ; comptage des lignes incomplètes. IA mockée en test.
4. Mode expert : constructeur de filtres sans IA, même garde-fou.
5. Export CSV/XLSX du résultat.

## Contrats utilisés
`SqlGuard`, `GuardVerdict`, `QuestionAnswerer`, `Answer`, `LLMProvider`, `ALLOWED_QUERY_VIEW`, `MAX_QUERY_ROWS`.

## Questions à poser à Alexandre
Liste de questions types pour la démo et les tests d'acceptation.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
