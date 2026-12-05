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
Seuil de dérive (posé sur #1 le 5 déc, option A appliquée en attendant). Règle de priorité : tranchée.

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
  - Route JSON du score expliqué demandée au chef (issue #5). PR #6.
  - Prochaine étape : selon la réponse d'Alexandre, brancher la priorité dans `next_report` ; puis alerte
    de dérive.
- 5 déc (lot 2, branche `controle/priorite-et-derive`) :
  - **Décision d'Alexandre** : file de revue triée par **impact puis ancienneté** (`cle_priorite`).
  - **Rapport suivant branché** sur la priorité : `diagbase/review/priorite.py` —
    `rapport_suivant(session, user, apres=None, cle=cle_priorite, now=None) -> int | None` ;
    `service.next_report(session, user, after_id=None) -> int | None` (signature inchangée) lui délègue.
    Saute les verrous actifs d'un collègue (verrou expiré = libre, son propre verrou gardé) ; avec
    `apres`, renvoie le suivant dans l'ordre de la file en bouclant ; si `apres` a quitté la file
    (décidé), renvoie le plus urgent ; ne renvoie jamais `apres` lui-même (`None` = rien d'autre).
  - **Fonctions publiques pour l'équipe Interface (signatures stables)** :
    `file_de_revue(session, cle=cle_priorite, now=None) -> list[EntreeFile]` (`EntreeFile.to_dict()` :
    `rapport_id, impact, en_revue_depuis, score, nb_erreurs_bloquantes, verrou_par`) et
    `next_report` / `rapport_suivant` ci-dessus. La route `GET /api/revue` trie encore par `maj_le` :
    à l'Interface de l'aligner sur `file_de_revue` (je ne touche pas `diagbase/api/`).
  - **Alerte de dérive** : `diagbase/quality/derive.py` — `detecter_derives(points, taille_fenetre=20,
    echantillon_min=10, seuil_points=10.0) -> list[AlerteDerive]` (pure, sans base ni horloge) et
    `points_depuis_base(session, depuis=None) -> list[PointScore]`. Groupes : par type de diagnostic et
    par cabinet (`diagnostiqueur.raison_sociale` extraite) ; fenêtre glissante en nombre de rapports
    (20 derniers vs 20 précédents, moitié/moitié pour un petit groupe, ≥ 10 par côté sinon silence) ;
    **premier score de chaque rapport seulement** (un re-score après correction masquerait la baisse).
    `AlerteDerive.message` : explication en français ; `to_dict()` pour l'API. Aucun envoi.
    L'indicateur global `ops.score_drift` (Interface) reste tel quel.
  - Seuil : options A (10 points, recommandée, appliquée), B (15 % relatif), C (statistique) posées
    sur #1. Prochaine étape : selon la réponse, ajuster `SEUIL_POINTS` ; exposer les alertes (Interface,
    via issue) ; puis brouillon de revue et standardisation au-delà des 4 champs.
