# Équipe Qualité & CI

**Mission** : vérifier que tout marche vraiment, de bout en bout, sans avoir écrit le code testé ; tenir la CI
et l'environnement Docker.
**Dossiers** : `tests/e2e/`, `docs/qa/`, `.github/`, `Dockerfile`, `docker-compose.yml`.
**Spec** : tout, en particulier §1 (objectif « réponse en 30 secondes ») et le principe « fiabilité d'abord ».

## À faire (par priorité)
1. CI : le job `web` (lint, build, Vitest) est posé et s'active dès que `web/package.json` existe ; ajouter un service PostgreSQL 16 aux vérifications (en plus de SQLite) ; seuil de couverture.
2. `docker-compose.yml` : base, application, workers ; démarrage en une commande sur les données synthétiques.
3. E2E : jeu synthétique complet → pipeline → revue → question en français, IA mockée. Mesure : part validée
   automatiquement, part en revue, aucune valeur inventée (chaque valeur versée a sa citation dans le PDF).
4. Tests de sécurité transverses : chaque endpoint a un rôle, garde-fou SQL, aucun appel réseau.
5. Relecture des PR à la demande du chef : rapport dans `docs/qa/`.

## Questions à poser à Alexandre
Seuil de couverture visé.

## Journal
- 5 déc : équipe créée par le chef. Première CI (ruff, mypy, pytest) posée par le chef dans
  `.github/workflows/tests.yml` ; elle t'appartient désormais.
- 5 déc (lot 1, branche `qualite/ci-postgres-docker`) : service PostgreSQL 16 dans la CI
  (`DIAGBASE_TEST_DATABASE_URL`), `Dockerfile`, `docker-compose.yml` (db + app qui lance pytest), `docs/qa/README.md`.
  Seuil de couverture appliqué en attente d'Alexandre : `--cov-fail-under=70` (options 60 / 70 / 85 postées
  sur l'issue #1, recommandation 70). Reste : E2E, tests de sécurité, workers dans compose quand ils existeront.
