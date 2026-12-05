# Commandes courantes de DiagBase. `make aide` liste les cibles.
# Pré-requis : Python 3.12, tesseract (+ langue fra) ; Docker pour `make docker` et `make pg`.

PY ?= .venv/bin/python
VENV_BIN := .venv/bin
PG_URL ?= postgresql+psycopg://postgres:postgres@127.0.0.1:5432/diagbase_test

.PHONY: aide installer verifier lint types tests couverture pg tests-pg e2e demo serveur worker \
        benchmark captures docker migration nettoyer

aide:  ## Liste les cibles
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | sort

installer:  ## Crée .venv et installe le projet + outils de dev + Chromium pour Playwright
	python3.12 -m venv .venv
	$(VENV_BIN)/pip install -e ".[dev]"
	$(PY) -m playwright install chromium

verifier: lint types couverture  ## Tout ce que la CI vérifie (hors PostgreSQL et e2e)

lint:  ## Ruff (erreurs + format)
	$(VENV_BIN)/ruff check . && $(VENV_BIN)/ruff format --check .

types:  ## Mypy
	$(VENV_BIN)/mypy

tests:  ## Tests rapides (SQLite, IA mock, sans navigateur)
	$(VENV_BIN)/pytest -q

couverture:  ## Tests + seuil de couverture du cœur (> 80 %)
	$(VENV_BIN)/pytest -q --cov && $(PY) scripts/check_coverage.py

pg:  ## Lance un PostgreSQL 16 jetable (Docker) pour les tests marqués « postgres »
	docker run -d --rm --name diagbase-pg-test -p 5432:5432 \
	  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=diagbase_test postgres:16

tests-pg:  ## Tests PostgreSQL (rôle lecture seule, statement_timeout) ; voir `make pg`
	DIAGBASE_TEST_PG_URL=$(PG_URL) $(VENV_BIN)/pytest -q -m postgres

e2e:  ## Test de bout en bout dans Chromium (captures dans test-results/)
	$(VENV_BIN)/pytest -q -m e2e tests/e2e

demo:  ## Base SQLite locale + 200 PDF de démo traités (./var)
	DIAGBASE_DEMO_ACCOUNTS=true $(VENV_BIN)/diagbase init && $(VENV_BIN)/diagbase demo --n 200

serveur:  ## Application sur http://localhost:8000 avec worker intégré
	DIAGBASE_EMBEDDED_WORKER=true $(VENV_BIN)/uvicorn diagbase.main:app --reload

worker:  ## Workers seuls (si le serveur tourne sans worker intégré)
	$(VENV_BIN)/diagbase worker

benchmark:  ## Régénère docs/resultats.md (ajouter ARGS=--reel avec une clé d'API)
	$(PY) scripts/benchmark.py --n 200 $(ARGS)

captures:  ## Régénère docs/captures/*.png
	$(PY) scripts/captures.py --n 200

docker:  ## Démo complète : PostgreSQL + application + worker
	docker compose up --build

migration:  ## Nouvelle migration Alembic : make migration M="description"
	$(VENV_BIN)/alembic revision --autogenerate -m "$(M)"

nettoyer:  ## Supprime les données locales (./var) et les caches
	rm -rf var .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage test-results
