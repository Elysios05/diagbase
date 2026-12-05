# Équipe Qualité & CI

**Mission** : vérifier que tout marche vraiment, de bout en bout, sans avoir écrit le code testé ; tenir la CI,
Docker et le benchmark.
**Fichiers** : `tests/e2e/`, `.github/`, `Dockerfile`, `docker/`, `docker-compose.yml`, `.dockerignore`,
`benchmark.py`, `scripts/benchmark.py`, `scripts/check_coverage.py`, `scripts/captures.py`, `docs/qa/`,
`docs/resultats.md`. **Tests** : `tests/test_benchmark.py`, `tests/e2e/`.

## Où en est le code (reprise du 5 déc)
CI verte (ruff, mypy, tests avec PostgreSQL 16, couverture du cœur ≥ 80 %, e2e Playwright). Benchmark sur 200
PDF (mode mock). **Jamais vérifié** : `docker compose up --build` sur un vrai poste, mode IA réel.

## Prochaines tâches (à confirmer par le chef)
1. Job CI `web` (lint, build, Vitest) dès que `web/package.json` existe ; e2e Playwright qui suit la bascule
   HTMX → React écran par écran.
2. Guide pour qu'Alexandre valide lui-même `docker compose up --build` sur son ordinateur.
3. Rapport de relecture des PR à la demande du chef (`docs/qa/`).

## Questions à poser à Alexandre
Seuil de couverture global (en plus du cœur).

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
