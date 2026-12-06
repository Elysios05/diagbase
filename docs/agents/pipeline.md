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
- 6 déc — issue #36 (gros arriéré), PR #55. Mesure : 1 000 PDF démo en 196 s (~307/min), arrêt brutal inclus. Nouveau module `diagbase/pipeline/arriere.py` :
  - **priorités** : un dépôt fait par une personne (page, API) passe avant l'arriéré des sources
    automatiques (`dossier-surveille`, `demo`, `benchmark`) ; 1/4 de chaque lot reste réservé à l'arriéré
    (jamais affamé). Pas de nouvelle colonne : on s'appuie sur `depose_par`.
  - **débit** : plafond optionnel d'extractions lancées par minute, paramètre `debit_extractions_minute`
    (table `parametres`, absent ou 0 = sans plafond), compté dans le journal (tient aux redémarrages et à
    plusieurs workers).
  - **progression** : `progression(session)` → nombres par état, terminés, en attente d'une personne,
    en file, débit récent, temps restant estimé. Pas encore affiché : issue #56 (interface).
  - **reprise** : rien de spécial à faire (une étape = une transaction, watchdog). Corrigé : un fichier du
    dossier surveillé déjà enregistré au moment d'un arrêt est rangé au redémarrage, plus « refusé ».
  - Tests : `tests/pipeline/` ; charge courte (20 PDF de la démo, arrêt brutal à mi-course puis reprise)
    par défaut ; grande version : `DIAGBASE_TEST_CHARGE=1000 pytest -m charge tests/pipeline`.
  - **À trancher par Alexandre** (commentaire sur l'issue #36) : règle de priorité, débit par défaut,
    délai de reprise après arrêt (watchdog 10 min). Défauts actuels = mes recommandations.
  - Prochaine étape : issue #35 (alerte quand un worker ne bat plus) ou #37 selon le chef.
