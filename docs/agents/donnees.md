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
3. Annulation d'une fusion de biens (support côté modèle : historique de fusion).

## Questions à poser à Alexandre
Volume et variété de la démo ; durées de validité si un type est ajouté.

## Journal
- 5 déc : équipe créée à la reprise (structure du calendrier de l'Avent). Rien de commencé.
