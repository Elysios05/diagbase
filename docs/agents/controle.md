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
Règle de priorité de la file (posée sur #1, en attente) ; seuil de dérive.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc (branche `controle/score-explique`) :
  - **Score expliqué** : `diagbase/quality/explication.py` — `expliquer_score(rapport)` /
    `expliquer_evaluation(dict)` lisent **l'évaluation enregistrée** (aucun ré-calcul du moteur) et rendent,
    par critère : poids, poids effectif (renormalisé si un critère est non applicable), points, points perdus,
    raison en français, champs en cause, contrôles (dont neutralisés) ; plus pénalités, erreurs bloquantes,
    synthèse et une ligne d'ajustement (arrondi ou plancher 0). Garantie testée :
    Σ points − Σ pénalités + ajustement = score enregistré ; sinon `EvaluationIncoherente` (jamais
    d'explication fausse). Le moteur note désormais `champs` sur chaque contrôle (rétrocompatible : les
    anciennes évaluations sans `champs` s'expliquent quand même, sans champs en cause).
  - **Priorité de la file** : `diagbase/review/priorite.py` — `file_de_revue(session, cle=cle_priorite)` ;
    règle recommandée (impact = taille du plus gros groupe de cause partagé, puis ancienneté en revue lue
    dans le journal, puis id). Question posée à Alexandre sur #1 ; **pas encore branchée** sur
    `next_report` ni sur l'API tant qu'il n'a pas tranché.
  - Route JSON du score expliqué demandée au chef par issue (l'équipe Interface la branchera).
  - Prochaine étape : selon la réponse d'Alexandre, brancher la priorité dans `next_report` ; puis alerte
    de dérive.
