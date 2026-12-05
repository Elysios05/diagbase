# Équipe Pipeline

**Mission** : machine à états, workers idempotents, reprises, watchdog, dépôt et déduplication.
**Fichiers** : `diagbase/pipeline/`. **Tests** : `tests/test_pipeline.py` (+ `tests/pipeline/`).
**Spec** : §4. **Contrat dont tu es propriétaire** (changement = issue au chef) : `pipeline/states.py`.

## Où en est le code (reprise du 5 déc)
Fait : machine à états de la spec, deux compteurs de reprise, watchdog, journal, dépôt par API et par dossier,
battement des workers. Détails : `docs/architecture.md`.

## Prochaines tâches (à confirmer par le chef)
1. Alertes : le battement des workers s'affiche mais n'alerte personne — proposer un mécanisme simple.
2. Traitement d'un **arriéré** (gros stock déposé d'un coup) : priorités, débit, reprise après arrêt
   (horizon, voir `docs/agents/chef.md`).
3. Reclassement d'un rapport mal typé (revenir à l'extraction avec un type forcé), journalisé.

## Questions à poser à Alexandre
Sortie de l'état `ERROR` ; canal d'alerte voulu.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
