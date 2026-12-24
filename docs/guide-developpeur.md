# Guide développeur

## Installer

Python 3.12, tesseract (avec la langue `fra`) pour l'OCR, Node.js 22 pour l'interface React (`web/`).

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

```bash
diagbase init
```

```bash
diagbase demo --domaine tous
```

```bash
cd web && npm ci && npm run build && cd ..
```

```bash
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app --reload
```

<http://localhost:8000> mène à l'interface React (`/app/`, construite dans `web/dist`). Pour
modifier les écrans avec rechargement à chaque sauvegarde : `cd web && npm run dev`
(http://localhost:5173/app/), voir [`web/README.md`](../web/README.md).

`diagbase init` applique les migrations Alembic, synchronise le référentiel des types, crée
les comptes de démonstration et charge la base de référence (`data/reference/*.csv`).
`diagbase demo` génère les documents fictifs, charge la base de référence du domaine, dépose tout et fait
tourner la pipeline. Le worker peut aussi tourner à part : `diagbase worker` (boucle) ou
`diagbase worker --once`.

### Démo par domaine

| Option de `diagbase demo` | Effet |
|---|---|
| `--domaine CODE` | démo de ce domaine : `immobilier`, `factures`, `baux`, `controle_technique` ; répétable ; `tous` = tous les domaines, dans l'ordre du registre ; sans l'option : immobilier seul |
| `--n N` | nombre de diagnostics immobiliers (défaut 200) |
| `--n-vitrine N` | nombre de documents de chaque vitrine (défaut 30) |
| `--source DOSSIER` | documents déjà générés (une vitrine reprend ceux de `DOSSIER/<code>/` s'ils existent, sinon les génère) |
| `--sans-pipeline` | déposer seulement, sans faire tourner les workers |

Une vitrine qui a déjà des documents n'est pas rechargée ; l'immobilier ne l'est pas dès que la base
contient un document (d'où l'ordre du registre, immobilier en tête, avec `--domaine tous`).

```bash
diagbase demo --domaine factures --domaine baux --n-vitrine 10
```

L'index plein texte des documents (passages) se reconstruit avec `diagbase passages --reconstruire`.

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
| `DIAGBASE_DOUBLE_LECTURE` | `false` | lit deux fois les champs critiques ; un désaccord part en revue (#217) |
| `DIAGBASE_LLM_MODEL_SECONDE_LECTURE` | vide | modèle de la seconde lecture (vide : celui de l'extraction) |
| `DIAGBASE_EMBEDDINGS_MODEL` | vide | modèle de la recherche par le sens (vide : mots seuls ; renseigné dans `docker-compose.yml`) |
| `DIAGBASE_WEBHOOKS_URL_INTERNES` | `false` | autorise les webhooks vers une adresse interne |
| `DIAGBASE_EMBEDDED_WORKER` | `false` | workers dans le processus web (démo) |
| `DIAGBASE_SECRET_KEY` | vide | signature des sessions ; vide, une clé aléatoire est créée une fois dans `DIAGBASE_DATA_DIR/cle_session` |
| `DIAGBASE_ACCES_ANONYME` | `true` | `false` : un compte est obligatoire, même pour consulter |
| `DIAGBASE_AUTH_TRUST_HEADER` | `false` | faire confiance à `X-Utilisateur` (derrière un proxy authentifiant uniquement) |
| `DIAGBASE_OCR_ENABLED`, `DIAGBASE_OCR_LANG` | `true`, `fra` | OCR de repli |
| `DIAGBASE_OCR_LECTURES_PARALLELES` | nombre de CPU, au plus 3 | lectures tesseract d'une même page menées en parallèle (#109) |
| `DIAGBASE_LECTURE_SCAN` | `tesseract` | `docling` ou `meilleure` : lecture des scans par Docling, extra `.[layout]` (~6 Go, modèles téléchargés au premier usage), non mesurée à ce jour (#108) |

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

```bash
cd web && npm run lint && npm run build && npm test -- --run
```

- Aucun test ne fait d'appel réseau : l'IA est en mode mock, `litellm.completion` est
  remplacé dans les tests du fournisseur réel.
- `tests/test_roles.py` échoue si une route ne déclare pas son rôle.
- Les empreintes de non-régression (`tests/qualite/empreintes.json`) figent les messages envoyés à
  l'IA, les schémas, la vue, l'OpenAPI et les sorties mock ; un changement volontaire se régénère
  avec `python -m tests.qualite.empreintes --regenerer`, en disant pourquoi dans la PR.
- `scripts/check_coverage.py` échoue si le cœur (pipeline, qualité, revue, garde-fou SQL) est
  couvert à moins de 80 %.
- Le test e2e (`tests/e2e/`) construit au préalable : `cd web && npm run build`. Il démarre un
  vrai serveur et pilote Chromium sur l'interface React : dépôt → extraction →
  revue avec alias → propagation → question → export ; captures dans `test-results/`.

## Ajouter un domaine

Un dossier `diagbase/domaines/<code>/`, une migration, une ligne dans le registre
(`diagbase/domaines/__init__.py`) et des tests dans `tests/domaines/<code>/` : pas-à-pas avec l'exemple des
factures dans [domaines.md](domaines.md#6-ajouter-un-domaine).

## Ajouter un type de document

Un type appartient à un domaine (`diagbase/domaines/<code>/`, voir [domaines.md](domaines.md)) ;
pour l'immobilier :

1. `domaines/immobilier/types.py` : une valeur de `TypeDiagnostic` et une entrée `TypeDefinition`
   dans `TYPES` (archétype, champs obligatoires, règle de validité, unité canonique, mots-clés),
   plus son libellé court.
2. `domaines/immobilier/schemas.py` : le modèle Pydantic de son résultat, ajouté à `SCHEMAS`.
3. `domaines/immobilier/extraction.py` : motifs de détection (`RULES`), consigne du prompt et
   lecteur mock.
4. `domaines/immobilier/controle.py` et `versement.py` : contrôles qualité et stockage selon
   l'archétype.
5. Une migration n'est nécessaire que si le modèle change ; `sync_referentiel` met la table
   `types_diagnostic` à jour au démarrage (`diagbase init`).

Le cœur (`extraction/`, `quality/`, `pipeline/`…) lit tout cela par le registre
(`diagbase.domaines.all_types()`, `domain_of_type()`) : il n'y a rien à y modifier.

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
python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20
```

Écrit `docs/resultats.md` : un tableau de synthèse (une ligne par domaine), puis une section par domaine,
l'immobilier en tête. Options :

| Option | Effet |
|---|---|
| `--domaine CODE` | ne mesure que ce domaine (répétable ; défaut : tous) |
| `--n N` | diagnostics immobiliers (défaut 200) |
| `--n-vitrine N` | documents de chaque vitrine (défaut 30) |
| `--liasses N`, `--scans-abimes N` | liasses et scans abîmés mesurés à part, immobilier (défaut 10 et 20 ; 0 = aucun) |
| `--reel` | mesure aussi un vrai modèle, si une clé est présente |

```bash
python scripts/benchmark.py --domaine factures --sortie /tmp/factures.md
```

Comparer deux rapports en ignorant la date et les durées (code de sortie 1 et différence s'ils
diffèrent) ; `--domaine` ne compare que la section d'un domaine, par exemple pour vérifier que
l'immobilier n'a pas bougé :

```bash
python scripts/compare_resultats.py --domaine immobilier avant.md docs/resultats.md
```


Les captures d'écran de `docs/captures/react/` sont produites par les scripts `web/scripts/captures*.py`
(serveur lancé, Chrome ou Chromium installé) ; voir `web/README.md`.

## Données de démonstration

`scripts/generer_demo.py` (graine fixe) produit les PDF fictifs de quatre cabinets
imaginaires, la base de référence CSV (avec fautes volontaires) et la vérité terrain. Chaque vitrine a son
générateur dans `diagbase/domaines/<code>/demo/` (deux mises en page, Word et scans, écarts plantés, base de
référence et vérité terrain), appelé par `diagbase demo` et le benchmark. Toutes les villes, rues, sociétés,
personnes et numéros sont inventés ; les identifiants des vitrines sont invalides par construction.
