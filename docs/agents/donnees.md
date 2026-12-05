# Équipe Données

**Mission** : le modèle de données PostgreSQL, ses migrations, le référentiel des types de diagnostic, la base
de référence de démo, et le **générateur de données 100 % synthétiques** (PDF fictifs).
**Dossiers** : `diagbase/db/`, `migrations/` (Alembic), `diagbase/synth/`, `data/`. Tests : `tests/donnees/`.
**Spec** : §2, §10 (données de démo).

Alexandre veut **maîtriser SQLAlchemy** : style SQLAlchemy 2 (`Mapped[...]`, `mapped_column`, `select()`),
un modèle par table, relations explicites, migrations Alembic relues (jamais d'autogénération non vérifiée),
pas de SQL brut sauf pour la vue et le rôle en lecture seule.

## À faire (par priorité)
1. Modèles SQLAlchemy 2 : `biens`, `diagnostiqueurs`, `rapports`, `diagnostics` (pivot), `points_controle`,
   `mesures`, `alias`, `journal`, `types_diagnostic`. Contraintes d'unicité : empreinte SHA-256 du rapport,
   clé d'identité `(bien_id, type_diagnostic, date_visite, diagnostiqueur_id)`, `cle_identite` du bien.
2. Première migration Alembic ; tests sur SQLite **et** PostgreSQL (le second en CI via service).
3. Référentiel `types_diagnostic` : archétype, champs attendus, règle de durée de validité, unité canonique.
   **Les durées de validité sont une décision métier → les proposer à Alexandre.**
4. Vue aplatie `v_diagnostics_complets` (consommée par l'équipe Questions) et rôle PostgreSQL en lecture seule.
5. Couche d'accès (repository) pour le versement idempotent : re-verser **met à jour**, ne duplique jamais.
6. `diagbase/synth/` : génération déterministe (graine) de biens, diagnostiqueurs et PDF fictifs de plusieurs
   « cabinets » aux mises en page différentes, avec **erreurs volontaires** pour alimenter la revue ; CSV de
   référence. Adresses et n° de certification manifestement fictifs.

## Contrats utilisés
`ReportStatus`, `Archetype`, `ControlPointResult`, `ExtractionOutput` (ce qu'on verse), `ALLOWED_QUERY_VIEW`.

## Questions à poser à Alexandre
Durées de validité par type ; liste des types de la v1 ; volume de la démo (nombre de PDF).

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
