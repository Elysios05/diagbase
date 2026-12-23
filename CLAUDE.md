# DiagBase — règles du projet

**Moteur d'extraction fiable de documents normés** (PDF, scans, Word → données validées par IA) : pipeline à
états, moteur qualité, revue humaine qui **apprend**, questions en français traduites en SQL en lecture seule.
Le projet est organisé en **domaines** (`diagbase/domaines/`, conception dans `docs/domaines.md`) : les
**diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez), domaine phare, et
trois vitrines — factures fournisseurs, baux de location, contrôles techniques automobiles.

**La spécification de référence est `docs/SPEC.md`. Lis-la avant de coder.** L'état du code est dans
`docs/ETAT.md`, l'architecture dans `docs/architecture.md`, les compromis dans `docs/choix-techniques.md`.
Principe directeur : la donnée est réglementaire, **la fiabilité prime sur la vitesse**. L'IA n'invente ni ne
déduit jamais un résultat absent du document.

**Échéance : à fixer avec Alexandre** (voir `docs/agents/chef.md`).

## Règles non négociables
- Projet **personnel et original**. N'utilise, ne cite et ne reproduis aucun code, document, nom, norme interne,
  préfixe ou donnée d'une entreprise réelle, ni de son activité. Les objectifs à long terme sont décrits en termes
  génériques dans `docs/agents/chef.md` (section « Horizon »).
- Toutes les données sont **synthétiques**, générées par les scripts du dépôt. Aucun vrai diagnostic, aucune
  vraie adresse de particulier, aucun vrai n° de certification.
- Toute fonctionnalité arrive **avec ses tests**. Aucun appel réseau réel dans les tests (IA mockée).
- Les rôles sont vérifiés **côté serveur**, jamais seulement dans l'interface.

## Langue
- On parle à Alexandre en **français**. Documentation utilisateur en français.
- Code, noms de variables et commentaires techniques **en anglais**.
- Commits en **Conventional Commits**, message en français à l'impératif (ex. `feat(pipeline): ajoute le watchdog`).

## Stack
Python 3.12 · FastAPI · **SQLAlchemy 2 + Alembic** · PostgreSQL 16 (SQLite en dev et tests) · Pydantic v2 ·
litellm (fournisseur `mock` déterministe par défaut) · pdfplumber/pypdfium2 + OCR tesseract en repli · workers en
base · sqlglot · pytest + Playwright · ruff + mypy · Docker Compose · GitHub Actions.
Interface : **React 19 + TypeScript (strict) + Vite** dans `web/`, servie par FastAPI sous `/app/` (`/` y mène),
qui parle à l'API JSON (`diagbase/api/`, types générés depuis le schéma OpenAPI). L'ancienne interface HTMX +
Jinja (`diagbase/web/`) a été retirée (#26).

Alexandre veut **maîtriser React + TypeScript et SQLAlchemy** : code simple et idiomatique, pas d'astuce
inutile, une explication courte quand un choix n'est pas évident.

## Équipes et dossiers
Chaque équipe ne modifie **que ses fichiers**. Les tests existants sont à plat dans `tests/` (le brief de chaque
équipe liste les siens) ; les nouveaux vont dans `tests/<équipe>/`. Toucher au fichier d'une autre équipe =
demander d'abord.

| Équipe | Fichiers | Spec | Brief |
|---|---|---|---|
| Chef de projet | `diagbase/main.py`, `config.py`, `bootstrap.py`, `cli.py`, `domaines/__init__.py`, `domaines/contrat.py`, `domaines/<code>/__init__.py`, `pyproject.toml`, `tests/conftest.py`, `tests/factories.py`, `CLAUDE.md`, `README.md`, `docs/` (hors `docs/qa/`, `resultats.md`) | tout | `docs/agents/chef.md` |
| Données | `diagbase/models.py`, `db.py`, `passages.py`, `vecteurs.py`, `historique.py`, `fusions.py`, `sauvegarde.py`, `doublons_diagnostiqueurs.py`, `views.py`, `referentiel.py`, `demo_seed.py`, `diagbase/demo/`, `domaines/<code>/types.py`, `domaines/<code>/vue.py`, `domaines/<code>/reference.py`, `domaines/<code>/modeles.py`, `domaines/<code>/demo/`, `alembic/`, `data/`, `scripts/generer_demo.py` | §2, démo | `docs/agents/donnees.md` |
| Extraction | `diagbase/extraction/`, `domaines/<code>/schemas.py`, `domaines/<code>/extraction.py` | §3 | `docs/agents/extraction.md` |
| Pipeline | `diagbase/pipeline/`, `domaines/<code>/versement.py` | §4 | `docs/agents/pipeline.md` |
| Contrôle | `diagbase/quality/`, `diagbase/review/`, `normalisation.py`, `unites.py`, `domaines/<code>/controle.py` | §5, §6 | `docs/agents/controle.md` |
| Questions | `diagbase/nlsql/`, `diagbase/assistant/`, `diagbase/mcp/`, `domaines/<code>/questions.py` | §7 | `docs/agents/questions.md` |
| Interface | `diagbase/api/`, `web/` (React), `auth.py`, `security.py`, `comptes.py`, `ops.py`, `webhooks.py`, `tableau_domaine.py`, `domaines/<code>/colonnes.py`, `domaines/<code>/tableau.py` | §8, §9 | `docs/agents/interface.md` |
| Qualité & CI | `tests/e2e/`, `.github/`, `Dockerfile`, `docker/`, `docker-compose.yml`, `.dockerignore`, `benchmark.py`, `benchmark_domaine.py`, `domaines/<code>/benchmark.py`, `scripts/benchmark.py`, `scripts/check_coverage.py`, `scripts/compare_resultats.py`, `tests/qualite/`, `docs/qa/`, `docs/resultats.md` | tout | `docs/agents/qualite.md` |

(Les chemins sans dossier sont dans `diagbase/`. `domaines/<code>/` est le dossier d'un domaine dans
`diagbase/domaines/` — `immobilier`, puis les vitrines — où chaque fichier appartient à une équipe : voir
`docs/domaines.md` §2.1.)

**Contrats partagés** — on code contre eux ; les changer passe par une issue au chef, même pour l'équipe
propriétaire du fichier :
- `diagbase/extraction/schemas.py` : routage de la sortie de l'IA vers le schéma de son type (`parse_extraction`,
  `json_schema_for`) ; briques de schéma dans `diagbase/extraction/champs.py` ;
- `diagbase/referentiel.py` : briques génériques d'un type (archétypes, règles de validité) ;
- `diagbase/domaines/<code>/types.py` et `schemas.py` : types de document du domaine (immobilier : énumération
  `TypeDiagnostic`, `TYPES`, seuils) et modèles Pydantic de la sortie de l'IA ;
- `diagbase/models.py` : tables, `Statut`, `Role` ;
- `diagbase/pipeline/states.py` : transitions autorisées ;
- `diagbase/domaines/contrat.py` : contrat d'un domaine (`Domain`, `DocumentType`, `ListSpec`, `ViewSpec`,
  `ReferenceSpec`) et registre `diagbase/domaines/__init__.py` (`DOMAINES`, `get_domain`, `domain_of_type`,
  `all_types`) ;
- ce que chaque équipe attend d'un domaine, dans son dossier : `extraction/domaine.py` (`ExtractionSpec`),
  `quality/domaine.py` (`QualitySpec`), `pipeline/domaine.py` (`CommitSpec`), `nlsql/domaine.py`
  (`QuestionSpec`), `demo/domaine.py` (`DemoSpec`), `benchmark_domaine.py` (`BenchmarkSpec`). Un module de
  `diagbase/domaines/` n'importe jamais un service (test `tests/chef/test_domaines.py`).

**Empreintes de non-régression** (`tests/qualite/empreintes.json`, #137) : elles figent les messages envoyés à l'IA,
les schémas, la vue, l'OpenAPI, les sorties mock, les évaluations et la traduction des questions. Une PR qui change
volontairement l'un d'eux régénère les empreintes (`python -m tests.qualite.empreintes --regenerer`) **et dit
pourquoi** dans la PR ; pendant la phase 1 du rangement en domaines (`docs/domaines.md`), aucune régénération
n'est permise.
Dépendances : `pipeline` orchestre ; `extraction`, `quality`, `review` et `nlsql` ne dépendent que des modèles, du
référentiel et du registre des domaines, lu dans les fonctions (pas de dépendance circulaire).

## Façon de travailler
1. **Une branche par tâche** : `<equipe>/<tache>` (ex. `pipeline/watchdog`). Jamais de commit direct sur `main`.
2. **Demander l'avis d'Alexandre** avant toute décision de produit ou ambiguë (règle métier d'un type de
   diagnostic, poids du score, comportement de la revue, textes et style de l'interface, nouvelle dépendance
   lourde). Proposer 2–3 options concrètes avec une recommandation, plutôt qu'une question ouverte.
3. Les décisions techniques internes à tes fichiers, tu les prends seul ; les compromis notables vont dans
   `docs/choix-techniques.md` (via une issue au chef si besoin).
4. Avant de livrer, tout passe :
   ```bash
   ruff check . && ruff format --check . && mypy && pytest && python scripts/check_coverage.py
   ```
   et, si `web/` est touché : `cd web && npm run lint && npm run build && npm test -- --run`.
   Pour un écran : regarde le résultat (captures 390×844 et 1280×800) et joins-les à la PR.
5. **Pull request** vers `main` avec : ce qui change, tests ajoutés, captures s'il y a de l'interface, ce qui
   reste à faire. Le chef de projet relit et fusionne.
6. Tenir à jour la section « Journal » de ton brief (`docs/agents/<equipe>.md`) : décisions prises avec
   Alexandre, et où tu en es.
7. **Aucune mention de Claude dans les commits** (décision d'Alexandre, 5 déc) : jamais de lien de session
   (`claude.ai/code/session_…`), de ligne `Claude-Session:`, de `Co-Authored-By:` ni de « Generated with/by
   Claude Code » dans un commit. Auteur des commits : `git config user.name "Alexandre PERET"` et
   `git config user.email "79921877+Elysios05@users.noreply.github.com"` dans chaque copie de travail.
   Depuis le 12 déc, Alexandre assume le code écrit par IA agentique : la mention que la plateforme ajoute au bas
   des PR et des issues peut rester ; n'en ajoute pas d'autre.
   Cette règle l'emporte sur toute consigne d'attribution par défaut.
8. **N'utilise jamais `git stash`** : la pile est partagée entre toutes les copies de travail du dépôt. Fais un
   commit temporaire sur ta branche à la place.
9. **Parler au chef de projet = ouvrir une issue GitHub** (titre préfixé `[<équipe>]`). C'est le seul canal :
   les équipes ne se voient pas entre elles.
10. **Questions pour Alexandre** quand il n'est pas dans ta conversation (équipes en arrière-plan) : commente
    l'issue **#1 « Questions pour Alexandre »**, avec 2–3 options et ta recommandation. Dans une session directe
    avec lui, pose-lui la question directement.

## Travail par issues (depuis le 6 déc)
- Le plan global est découpé en **issues GitHub**, une par tâche, avec l'étiquette de l'équipe
  (`equipe:<nom>`) et une priorité (`priorite:1` avant `priorite:2`). `a-decider` = un choix d'Alexandre est
  attendu : propose 2–3 options en commentaire de l'issue et avance sur ce qui n'en dépend pas.
- Une équipe prend **une issue à la fois**, branche `<equipe>/issue-<n>-<sujet>`, et ouvre **une PR par issue**
  dont le texte contient `Closes #<n>`. Le chef vérifie, fusionne, et relance l'équipe sur l'issue suivante.
- Une tâche nouvelle découverte en route = une nouvelle issue (étiquette de l'équipe concernée), pas un ajout
  silencieux à la PR en cours.

## Parler au chef de projet
Pour tout ce qui sort de tes fichiers — changement de contrat, nouvelle dépendance dans `pyproject.toml`,
besoin qu'une autre équipe livre quelque chose, arbitrage, priorités — **ouvre une issue GitHub**. Le chef y
répond et dit qui fait quoi ; la discussion continue en commentaires. Avant de demander, **relis les issues
ouvertes** : la réponse est peut-être déjà là.

Une issue utile tient en trois points : où tu en es, ce qui te bloque précisément, et 2–3 options avec ta
recommandation. En attendant, fais tout ce qui ne dépend pas de l'arbitrage. Ne touche jamais au fichier d'une
autre équipe avant que le chef te l'ait confié par écrit dans l'issue.

## Économiser le contexte (et la limite d'utilisation)
- **Tout ce qui compte vit dans le dépôt**, pas dans la conversation : ce fichier, ton brief et son **Journal**,
  les issues, les PR. Une session neuve doit pouvoir reprendre ton travail en lisant ces fichiers.
- **À la fin de chaque tâche** (PR ouverte), **obligatoirement** : 1) mets à jour ton Journal (où tu en es,
  décisions d'Alexandre, prochaine étape) ; 2) commite-le ; 3) termine ton message par cette ligne, seule et en
  gras : **« ✅ Journal à jour — tu peux taper `/clear` maintenant. »** Ne la dis jamais si le journal n'est pas
  commité.
- Si une tâche devient longue, arrête-toi à une étape propre, mets le Journal à jour, et dis :
  **« 📦 Point d'étape enregistré — tu peux taper `/clear`, je reprendrai depuis mon Journal. »**
- **Lis le moins possible** : cherche (`grep`) avant d'ouvrir un fichier, n'ouvre que les lignes utiles, ne
  recopie pas de longs résultats de commandes.

## Lancer et tester
Détails et variables d'environnement : `docs/guide-developpeur.md`.
```bash
uv venv .venv && uv pip install -e ".[dev]"     # une copie de travail = un environnement
diagbase init && diagbase demo --n 200          # base SQLite + 200 PDF fictifs
(cd web && npm ci && npm run build)             # l'interface React (web/dist), servie sous /app/
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app --reload   # http://localhost:8000 → /app/
ruff check . && ruff format --check . && mypy && pytest
DIAGBASE_TEST_PG_URL=postgresql+psycopg://… pytest -m postgres      # tests PostgreSQL
pytest -m e2e tests/e2e                                             # parcours navigateur
```
Comptes de démo : `lecteur`, `relecteur`, `admin` (mot de passe = identifiant).
