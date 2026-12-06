# Équipe Données

**Mission** : modèle de données, migrations, référentiel des types, vue de requête, rôle en lecture seule,
générateur de données **100 % synthétiques**.
**Fichiers** : `diagbase/models.py`, `db.py`, `views.py`, `referentiel.py`, `demo_seed.py`, `diagbase/demo/`,
`alembic/`, `data/`, `scripts/generer_demo.py`. **Tests** : `tests/test_modele.py`, `tests/test_generateur.py`
(+ `tests/donnees/`). **Spec** : §2 et données de démo.
**Contrats dont tu es propriétaire** (changement = issue au chef) : `models.py`, `referentiel.py`.

Alexandre veut **maîtriser SQLAlchemy** : style SQLAlchemy 2 (`Mapped[...]`, `mapped_column`, `select()`),
relations explicites, migrations Alembic écrites et relues à la main, SQL brut seulement là où il est
indispensable (vue, rôle, `statement_timeout`).

## Où en est le code (reprise du 5 déc)
Fait : tables du §2, clé d'identité anti-doublon, référentiel avec ERP et Carrez, migrations 0001–0004
(montées/descendues sur PostgreSQL 16 et SQLite), vue `v_diagnostics_complets`, rôle `diagbase_lecture`,
générateur de 200 PDF fictifs (4 cabinets, scans, erreurs volontaires, vérité terrain). Détails :
`docs/ETAT.md`, `docs/architecture.md`.

## Prochaines tâches (à confirmer par le chef)
1. Relire le modèle avec les yeux d'Alexandre : là où le code n'est pas idiomatique SQLAlchemy 2, le simplifier
   (sans changer le schéma) ; proposer au chef une courte doc « comment lire le modèle ».
2. Termites dans les données de démo si absent ; documents Word (.docx) fictifs si l'Extraction les prend en
   charge (horizon, voir `docs/agents/chef.md`).
3. ~~Annulation d'une fusion de biens~~ : fait (issue #28, voir Journal).

## Questions à poser à Alexandre
Volume et variété de la démo ; durées de validité si un type est ajouté.

## Journal
- 5 déc : équipe créée à la reprise (structure du calendrier de l'Avent). Rien de commencé.
- 6 déc — issue #28 (`donnees/issue-28-annulation-fusion`) : historique et annulation des fusions.
  - Table `fusions` (modèle `Fusion`, migration `0005` écrite à la main, montée/descente testée sur SQLite ;
    test PostgreSQL prêt, sauté sans `DIAGBASE_TEST_PG_URL`). Colonnes : `entite` (`bien` | `diagnostiqueur`),
    `source_id`, `cible_id`, `acteur`, `fusionne_le`, `avant`/`apres` (JSON des lignes touchées : les deux
    entités, leurs diagnostics, points de contrôle et mesures), `annulee_le`, `annulee_par`.
  - Nouveau module `diagbase/fusions.py` (à ajouter aux fichiers de l'équipe Données dans `CLAUDE.md`).
    API publique pour l'équipe Interface :
    - `capturer_etat(session, entite, source_id, cible_id) -> dict` : à appeler **avant** la fusion ;
    - `enregistrer_fusion(session, entite, source_id, cible_id, avant, acteur) -> Fusion` : **juste après** ;
    - `annuler_fusion(session, fusion_id: int, acteur: str) -> Fusion` : remet les lignes exactement comme
      avant (mêmes id, dates, `maj_le`), journalise `annulation_fusion` ; lève `FusionNonAnnulable`
      (sous-classe de `ValueError`, à traduire en HTTP 409) si fusion inconnue, déjà annulée, si une fusion
      plus récente touche les mêmes entités (« annule d'abord n° … ») ou si les données ont changé depuis ;
    - `lister_fusions(session, limite=100) -> list[Fusion]` : plus récentes d'abord.
    L'appelant fait `commit()` (ou `rollback()` après une erreur).
  - Choix technique : annulation refusée dès que les lignes ont changé depuis la fusion (aucune perte de
    données possible). Question posée à Alexandre sur l'issue #28 (refuser / annulation partielle).
  - Reste : l'équipe Interface branche `capturer_etat`/`enregistrer_fusion` dans `ops.merge_biens` et le
    bouton « Annuler » (issue #50). PR #49 ouverte.
