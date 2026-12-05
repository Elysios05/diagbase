# Équipe Pipeline

**Mission** : la machine à états qui fait avancer chaque rapport, ses workers idempotents, les reprises et le
watchdog.
**Dossiers** : `diagbase/pipeline/`. Tests : `tests/pipeline/`.
**Spec** : §4.

## À faire (par priorité)
1. Fonction unique de transition qui **refuse** tout ce qui n'est pas dans `ALLOWED_TRANSITIONS` et écrit une
   ligne de `journal` dans la même transaction.
2. Workers par état (un worker = un état) : extraction, analyse/notation, versement, archivage. File en base
   avec `SELECT … FOR UPDATE SKIP LOCKED` (repli SQLite sans verrou pour les tests).
3. Deux compteurs distincts : `retry_structure` (→ `REVIEW_REQUIRED` à 3) et `retry_donnees` (→ `REVIEW_REQUIRED`
   à 3). Seuil de validation : `QUALITY_THRESHOLD` et aucune erreur bloquante (`QualityReport.passes`).
4. Watchdog : remet en `DISCOVERED` les `EXTRACTING` bloqués au-delà d'un délai configurable.
5. Dépôt : empreinte SHA-256 ; fichier déjà connu → en revue : remplace et réinitialise ; en cours : refusé ;
   terminé : dédoublonné.
6. Tests avec des faux `DiagnosticExtractor` / `QualityScorer` (aucune dépendance aux autres équipes).

## Contrats utilisés
`ReportStatus`, `ALLOWED_TRANSITIONS`, `MAX_STRUCTURE_RETRIES`, `MAX_DATA_RETRIES`, `DiagnosticExtractor`,
`QualityScorer`, `QualityReport`, `Transition`.

## Questions à poser à Alexandre
Que faire d'un rapport en `ERROR` (relance manuelle par un administrateur ?) ; délai du watchdog.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
