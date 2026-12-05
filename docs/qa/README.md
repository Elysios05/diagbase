# Qualité : lancer les vérifications

## En local (sans Docker)
```bash
uv venv .venv && uv pip install -e ".[dev]"      # ou : python -m venv .venv && pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy && .venv/bin/pytest
```
Par défaut, les tests utilisent SQLite en mémoire. Les tests marqués `postgres` sont sautés tant que
`DIAGBASE_TEST_DATABASE_URL` n'est pas définie.

## Avec PostgreSQL (Docker)
```bash
docker compose up -d db
export DIAGBASE_TEST_DATABASE_URL=postgresql+psycopg://diagbase:diagbase_dev@localhost:5432/diagbase
.venv/bin/pytest
```
Ou tout dans Docker (base + tests, IA en mode `mock`) :
```bash
docker compose run --rm app            # lance pytest
docker compose run --rm app bash       # ouvre un shell
docker compose down -v                 # arrête et efface la base locale
```
Les mots de passe du dépôt sont des valeurs de développement jetables, jamais de vrais secrets.

## En CI (GitHub Actions)
`.github/workflows/tests.yml` : style (ruff), types (mypy), tests avec un service PostgreSQL 16 et couverture,
plus le job `web` qui s'active dès que `web/package.json` existe. Aucun appel réseau : IA mockée.

## Seuil de couverture
Actuellement `--cov-fail-under=70` (prudent au démarrage). À relever par paliers quand le code arrive.
