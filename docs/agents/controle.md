# Équipe Contrôle (moteur qualité + revue qui apprend)

**Mission** : noter chaque extraction contre la référence, et faire en sorte qu'**une correction répare tous
les rapports similaires**. C'est le cœur du projet.
**Fichiers** : `diagbase/quality/`, `diagbase/review/`, `normalisation.py`, `unites.py`.
**Tests** : `tests/test_qualite.py`, `tests/test_revue.py`, `tests/test_lecons.py` (+ `tests/controle/`).
**Spec** : §5, §6.

## Où en est le code (reprise du 5 déc)
Fait : score pondéré (poids = 100 vérifiés), alias transitifs sans cycle, unités canoniques, historisation,
qualité « fail-closed », revue en deux étapes avec propagation bornée et « N autres rapports corrigés »,
verrou de revue, triage par cause, validation forcée motivée. Benchmark : 52 interventions économisées sur 65.

## Prochaines tâches (à confirmer par le chef)
1. **Score explicable** : fournir, par rapport, le détail lisible de chaque critère (pour l'écran React).
2. Brouillon de revue et **priorité** dans la file de revue.
3. Alerte de **dérive** des scores (aujourd'hui affichée, sans alerte).
4. Standardisation au-delà des 4 champs actuels.

## Questions à poser à Alexandre
Règle de priorité de la file ; seuil de dérive.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
