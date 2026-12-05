# DiagBase — règles du projet

Base interrogeable des **diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz, termites, ERP…)
extraite automatiquement de PDF par IA : pipeline à états, moteur qualité, revue humaine qui **apprend**,
questions en français traduites en SQL en lecture seule.

**La spécification de référence est `docs/SPEC.md`. Lis-la entièrement avant de coder.**
Principe directeur : la donnée est réglementaire, **la fiabilité prime sur la vitesse**. L'IA n'invente ni ne
déduit jamais un résultat absent du document.

**Échéance : à fixer avec Alexandre** (voir `docs/agents/chef.md`).

## Règles non négociables
- Projet **personnel et original**. N'utilise, ne cite et ne reproduis aucun code, document, nom, norme interne,
  préfixe ou donnée d'une entreprise réelle (en particulier aucune référence à Air Liquide, au CTE, à l'oxygène
  ou à des essais de compatibilité de matériaux).
- Toutes les données sont **synthétiques**, générées par les scripts du dépôt. Aucun vrai diagnostic, aucune
  vraie adresse de particulier, aucun vrai n° de certification.
- Toute fonctionnalité arrive **avec ses tests**. Aucun appel réseau réel dans les tests (IA mockée).
- Les rôles sont vérifiés **côté serveur**, jamais seulement dans l'interface.

## Langue
- On parle à Alexandre en **français**. Documentation utilisateur en français.
- Code, noms de variables et commentaires techniques **en anglais**.
- Commits en **Conventional Commits**, message en français à l'impératif (ex. `feat(pipeline): ajoute le watchdog`).

## Stack
Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 (SQLite pour les tests) · Pydantic v2 · litellm
(mode **mock** déterministe sans clé) · pdfplumber/pypdfium2 + OCR en repli · workers en base
(`SELECT … FOR UPDATE SKIP LOCKED`) · sqlglot · pytest · ruff + mypy (strict) ·
front **React 19 + TypeScript (strict) + Vite** dans `web/`, qui parle à l'API FastAPI (types générés depuis
le schéma OpenAPI) · Docker Compose · GitHub Actions.

Alexandre veut **maîtriser React + TypeScript et SQLAlchemy** : code simple et idiomatique, pas d'astuce
inutile, une explication courte quand un choix n'est pas évident.

## Équipes et dossiers
Chaque équipe ne modifie **que ses dossiers** (et ses tests dans `tests/<équipe>/`). Toucher au dossier d'une
autre équipe = demander d'abord.

| Équipe | Dossiers | Spec | Brief |
|---|---|---|---|
| Chef de projet | `diagbase/core/`, `diagbase/app.py`, `pyproject.toml`, `tests/conftest.py`, `CLAUDE.md`, `docs/` | tout | `docs/agents/chef.md` |
| Données | `diagbase/db/`, `migrations/`, `diagbase/synth/`, `data/` | §2, démo | `docs/agents/donnees.md` |
| Extraction | `diagbase/extraction/` | §3 | `docs/agents/extraction.md` |
| Pipeline | `diagbase/pipeline/` | §4 | `docs/agents/pipeline.md` |
| Contrôle | `diagbase/scoring/`, `diagbase/review/` | §5, §6 | `docs/agents/controle.md` |
| Questions | `diagbase/nlsql/` | §7 | `docs/agents/questions.md` |
| Interface | `diagbase/api/`, `web/` (React) | §8, §9 | `docs/agents/interface.md` |
| Qualité & CI | `tests/e2e/`, `docs/qa/`, `.github/`, `Dockerfile`, `docker-compose.yml` | tout | `docs/agents/qualite.md` |

Les **contrats partagés** sont dans `diagbase/core/contracts.py` (statuts et transitions, archétypes, rôles,
format de sortie de l'extraction, interfaces `LLMProvider`, `DiagnosticExtractor`, `QualityScorer`,
`ReviewService`, `SqlGuard`, `QuestionAnswerer`…). On code contre ces interfaces. Besoin d'un changement de
contrat → le demander au chef de projet.

## Façon de travailler
1. **Une branche par tâche** : `<equipe>/<tache>` (ex. `pipeline/watchdog`). Jamais de commit direct sur `main`.
2. **Demander l'avis d'Alexandre** avant toute décision de produit ou ambiguë (règle métier d'un type de
   diagnostic, poids du score, comportement de la revue, textes de l'interface, nouvelle dépendance lourde).
   Proposer 2–3 options concrètes avec une recommandation, plutôt qu'une question ouverte.
3. Les décisions techniques internes à ton dossier, tu les prends seul.
4. Avant de livrer, tout passe :
   ```bash
   ruff check . && ruff format --check . && mypy && pytest
   ```
   et, si `web/` est touché : `cd web && npm run lint && npm run build` (+ tests Vitest).
   Pour un écran web : regarde le résultat (captures 390×844 et 1280×800) et joins-les à la PR.
5. **Pull request** vers `main` avec : ce qui change, tests ajoutés, captures s'il y a de l'interface, ce qui
   reste à faire. Le chef de projet relit et fusionne.
6. Tenir à jour la section « Journal » de ton brief (`docs/agents/<equipe>.md`) : décisions prises avec
   Alexandre, et où tu en es.
7. **Liens de session privés** : n'écris **jamais** de lien de session (`claude.ai/code/session_…`) ni de ligne
   `Claude-Session:` dans un commit, une PR, une issue ou un commentaire. Garde seulement `Co-Authored-By`.
8. **N'utilise jamais `git stash`** : la pile est partagée entre toutes les copies de travail du dépôt. Fais un
   commit temporaire sur ta branche à la place.
9. **Parler au chef de projet = ouvrir une issue GitHub** (titre préfixé `[<équipe>]`). C'est le seul canal :
   les équipes ne se voient pas entre elles.
10. **Questions pour Alexandre** quand il n'est pas dans ta conversation (équipes en arrière-plan) : commente
    l'issue **« Questions pour Alexandre »** (voir `docs/agents/chef.md`), avec 2–3 options et ta
    recommandation. Dans une session directe avec lui, pose-lui la question directement.

## Parler au chef de projet
Pour tout ce qui sort de ton dossier — changement de contrat dans `diagbase/core/contracts.py`, nouvelle
dépendance dans `pyproject.toml`, besoin qu'une autre équipe livre quelque chose, arbitrage, priorités —
**ouvre une issue GitHub**. Le chef y répond et dit qui fait quoi ; la discussion continue en commentaires.
Avant de demander, **relis les issues ouvertes** : la réponse est peut-être déjà là.

Une issue utile tient en trois points : où tu en es, ce qui te bloque précisément, et 2–3 options avec ta
recommandation. En attendant, fais tout ce qui ne dépend pas de l'arbitrage (au besoin avec un faux objet
qui respecte le contrat). Ne touche jamais au dossier d'une autre équipe avant que le chef te l'ait confié
par écrit dans l'issue.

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

## Conventions communes
- Base de test : SQLite en mémoire par défaut. Les tests qui exigent PostgreSQL portent le marqueur
  `@pytest.mark.postgres` et lisent `DIAGBASE_TEST_DATABASE_URL` ; sans cette variable, ils sont sautés.
- Base de l'application : variable `DIAGBASE_DATABASE_URL`. Modèle IA : `DIAGBASE_LLM_MODEL` ; valeur `mock` = mock.
- `reportlab` (dev) sert à fabriquer des PDF synthétiques ; `litellm` et `ocrmypdf` sont des extras
  (`.[llm]`, `.[ocr]`) : le code doit fonctionner et ses tests passer sans eux.
- Chaque copie de travail a son environnement : `uv venv .venv && uv pip install -e ".[dev]"`.

## Lancer et tester
```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest

# Interface (dès que web/ existe)
cd web && npm install && npm run dev   # http://localhost:5173
npm run lint && npm run build
```
