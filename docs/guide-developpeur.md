# Guide développeur

## Installer

Python 3.12, tesseract (avec la langue `fra`) pour l'OCR.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

```bash
sudo apt-get install -y tesseract-ocr tesseract-ocr-fra
```

## Lancer en local (SQLite, IA mock)

Les raccourcis du `Makefile` (`make aide`) enchaînent ces commandes : `make demo` puis
`make serveur`.

```bash
DIAGBASE_DEMO_ACCOUNTS=true diagbase init
```

```bash
diagbase demo --n 200
```

```bash
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app --reload
```

`diagbase init` applique les migrations Alembic, synchronise le référentiel des types et charge
la base de référence (`data/reference/*.csv`) ; avec `DIAGBASE_DEMO_ACCOUNTS=true`, il crée
aussi les comptes de démonstration (`lecteur`, `relecteur`, `admin`, mot de passe =
identifiant), à ne jamais activer en production. `diagbase demo` génère les PDF fictifs, dépose
tout et fait tourner la pipeline (il crée lui aussi les comptes de démonstration). Le worker peut
tourner à part : `diagbase worker` (boucle) ou `diagbase worker --once`.

Premier administrateur d'une base réelle (mot de passe provisoire demandé au clavier, à changer
à la première connexion) :

```bash
diagbase creer-compte --login prenom.nom --nom "Prénom Nom" --role admin
```

## Configuration (variables d'environnement)

| Variable | Défaut | Rôle |
|---|---|---|
| `DIAGBASE_DATABASE_URL` | `sqlite:///./var/diagbase.db` | base principale |
| `DIAGBASE_READONLY_DATABASE_URL` | vide | connexion du rôle `diagbase_lecture` (obligatoire en PostgreSQL pour les questions) |
| `DIAGBASE_READONLY_PASSWORD` | `lecture` | mot de passe du rôle créé par la migration |
| `DIAGBASE_AI_PROVIDER` | `mock` | `mock` ou `litellm` |
| `DIAGBASE_AI_MODEL` | `anthropic/claude-sonnet-5-5` | modèle litellm (la clé du fournisseur est lue par litellm, ex. `ANTHROPIC_API_KEY`) |
| `DIAGBASE_AI_PRICE_INPUT_PER_MTOK` / `_OUTPUT_` | 3 / 15 | prix pour l'estimation du coût |
| `DIAGBASE_QUALITY_THRESHOLD` | 60 | seuil par défaut (surchargé en administration) |
| `DIAGBASE_WATCHDOG_TIMEOUT_S` | 600 | délai avant remise en file d'une extraction bloquée |
| `DIAGBASE_SQL_MAX_ROWS` / `DIAGBASE_SQL_TIMEOUT_MS` | 500 / 5000 | garde-fou des requêtes |
| `DIAGBASE_DATA_DIR`, `DIAGBASE_INBOX_DIR`, `DIAGBASE_REFERENCE_DIR` | `./var`, `./var/inbox`, `./data/reference` | fichiers |
| `DIAGBASE_EMBEDDED_WORKER` | `false` | workers dans le processus web (démo) |
| `DIAGBASE_SECRET_KEY` | à changer | signature des sessions |
| `DIAGBASE_DEMO_ACCOUNTS` | `false` | comptes de démonstration créés par `diagbase init` (démo uniquement) |
| `DIAGBASE_AUTH_TRUST_HEADER` | `false` | faire confiance à `X-Utilisateur` (derrière un proxy authentifiant uniquement) |
| `DIAGBASE_OCR_ENABLED`, `DIAGBASE_OCR_LANG` | `true`, `fra` | OCR de repli |

## Tests et qualité

```bash
ruff check . && ruff format --check . && mypy
```

```bash
pytest --cov && python scripts/check_coverage.py
```

```bash
DIAGBASE_TEST_PG_URL=postgresql+psycopg://postgres@localhost:5432/diagbase_test pytest -m postgres
```

```bash
python -m playwright install chromium && pytest -m e2e tests/e2e
```

- Aucun test ne fait d'appel réseau : l'IA est en mode mock, `litellm.completion` est
  remplacé dans les tests du fournisseur réel.
- `tests/test_roles.py` échoue si une route ne déclare pas son rôle.
- `scripts/check_coverage.py` échoue si le cœur (pipeline, qualité, revue, garde-fou SQL) est
  couvert à moins de 80 %.
- Le test e2e (`tests/e2e/`) utilise le Chromium de `playwright install`, ou celui indiqué par
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. Il démarre un vrai serveur et pilote Chromium : dépôt → extraction →
  revue avec alias → propagation → question → export ; captures dans `test-results/`.

## Ajouter un type de diagnostic

1. `diagbase/referentiel.py` : une entrée `TypeDefinition` (archétype, champs obligatoires,
   règle de validité, unité canonique, mots-clés).
2. `diagbase/extraction/schemas.py` : le schéma Pydantic de son résultat, ajouté à `SCHEMAS`.
3. `diagbase/extraction/detection.py` et `prompts.py` : règles de détection et consignes.
4. `diagbase/pipeline/versement.py` : le stockage selon l'archétype.
5. Une migration n'est nécessaire que si le modèle change ; `sync_referentiel` met la table
   `types_diagnostic` à jour au démarrage (`diagbase init`).

## Ajouter un endpoint

Toute route déclare son rôle :

```python
@router.get("/api/exemple")
def exemple(user: CurrentUser = Depends(lecteur)) -> dict[str, str]: ...
```

`lecteur`, `relecteur`, `admin` ou `publique` (`diagbase.auth`). Une transition d'état passe
toujours par `diagbase.pipeline.states.transition()`.

## Migrations

```bash
alembic revision --autogenerate -m "description"
```

La vue `v_diagnostics_complets` est versionnée (`diagbase/views.py`, `VIEW_VERSION`) : une
migration qui change la vue la recrée avec sa version, puis redonne les droits au rôle lecture
seule (`create_readonly_role`).

## Benchmark et captures

```bash
python scripts/benchmark.py --n 200
```

Écrit `docs/resultats.md` (ajoutez `--reel` pour mesurer un vrai modèle si une clé est
présente).

```bash
python scripts/captures.py
```

Régénère les captures du README dans `docs/captures/` (base de démo temporaire, IA mock).

## Données de démonstration

`scripts/generer_demo.py` (graine fixe) produit les PDF fictifs de quatre cabinets
imaginaires, la base de référence CSV (avec fautes volontaires) et la vérité terrain. Toutes
les villes, rues, sociétés, personnes et numéros sont inventés.
