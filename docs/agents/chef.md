# Chef de projet — passage de relais

> **Session neuve ? Lis ce fichier en entier, puis `CLAUDE.md`, `docs/SPEC.md`, `docs/agents/historique-chef.md`
> et les issues ouvertes.** Tout ce qu'il faut pour reprendre est ici. Mets-le à jour à chaque décision.

**Rôle** : découper le travail, garder la cohérence entre équipes, tenir les contrats
(`diagbase/core/contracts.py`), relire et fusionner les PR, arbitrer, être le seul canal entre Alexandre et
les équipes en arrière-plan. **Dossiers** : `diagbase/core/`, `diagbase/app.py` (assemblage), `pyproject.toml`
(dépendances), `tests/conftest.py`, `CLAUDE.md`, `docs/`.

Structure reprise du projet `Elysios05/chrismas-calendar` (équipes, briefs avec Journal, issues comme canal,
une branche par tâche, PR relues par le chef).

## Organisation
- 7 équipes + chef (tableau dans `CLAUDE.md`) : **Données**, **Extraction**, **Pipeline**, **Contrôle**,
  **Questions**, **Interface**, **Qualité & CI**. Définies dans `.claude/agents/*.md`.
- **Lancer une équipe en arrière-plan** : outil Agent avec `subagent_type` = `donnees` / `extraction` /
  `pipeline` / `controle` / `questions` / `interface` / `qualite`, une **nouvelle** instance par lot,
  consigne courte : copie de travail, branche depuis `origin/main`, commit, push, PR via l'API REST, rapport en
  quelques lignes. Chaque équipe a son worktree : `git worktree add ../wt-<équipe> -b <équipe>/<tâche> origin/main`.
- **Session directe** : Alexandre peut ouvrir une session par équipe (« Tu es l'équipe X, lis `docs/agents/x.md` »).
  Elle parle au chef **uniquement par issues GitHub** (titre préfixé `[<équipe>]`).
- Questions des équipes à Alexandre : issue unique **#1 « Questions pour Alexandre »** ; le chef ne relaie dans
  sa conversation que l'important, avec **AskUserQuestion**, préfixé `[@equipe]`.
- **Modèle par tâche** (paramètre `model` de l'outil Agent) : `opus` pour l'architecture, l'extraction, le
  moteur qualité, la revue et le garde-fou SQL ; `sonnet` pour les tests, la doc, les écrans simples, les
  scripts ; `haiku` pour les vérifications triviales.

## Ordre de construction (dépendances)
1. **Lot 1 (en parallèle)** : Données (modèles + migration + synth minimal), Extraction (texte + mock +
   1 type : DPE), Pipeline (transitions + workers avec faux objets), Questions (garde-fou SQL seul),
   Qualité (CI PostgreSQL + Docker).
2. **Lot 2** : Contrôle (score puis revue), Interface (API + rôles + dépôt), Extraction (autres types).
3. **Lot 3** : assemblage `diagbase/app.py` par le chef, écrans de revue et de questions, tableau de bord,
   e2e complet sur la démo synthétique.

## Procédures
- **GitHub** : `gh api repos/Elysios05/diagbase/...` (REST). Clone superficiel : avant de fusionner,
  `git fetch --depth=80 origin +<branche>:refs/remotes/origin/<branche>` (le **`+` est obligatoire**) et
  vérifier que `git rev-parse origin/<branche>` = `head.sha` de la PR.
- **Fusionner une PR** : `git pull --depth=50 origin main`, `git merge --no-ff origin/<branche>`,
  `ruff check . && ruff format --check . && mypy && pytest`, `git -c push.negotiate=true push origin main`.
  Conflits fréquents attendus : `pyproject.toml` (garder les deux côtés), journaux (garder la version de l'équipe).
- **Contrats** : toute modification de `contracts.py` = PR du chef, annoncée dans l'issue de l'équipe qui l'a
  demandée.
- **Commits** : Conventional Commits en français, ligne de fin `Co-Authored-By` uniquement (pas de lien de
  session, cf. `CLAUDE.md`).
- **Surveillance des tickets** : seulement si Alexandre la demande (rythme à lui demander).

## Décisions d'Alexandre (à respecter)
- 5 déc : reprendre DiagBase avec la structure de développement du calendrier de l'Avent.
- Règles de `CLAUDE.md` d'origine conservées : projet personnel et original, données 100 % synthétiques,
  aucune référence à une entreprise réelle, tests obligatoires, IA mockée, code en anglais, doc en français.

- 5 déc : interface en **React + TypeScript + Vite** (dans `web/`), base **PostgreSQL + SQLAlchemy 2 + Alembic**.
  Alexandre veut maîtriser ces deux outils : code simple et idiomatique (consigne dans `CLAUDE.md`).
  Serveur en Python/FastAPI conservé (extraction IA et PDF).

## Choix par défaut du chef, à confirmer par Alexandre
- File de tâches **en base** (`SKIP LOCKED`) plutôt que RQ/Redis : un service de moins.
- `ERROR` est terminal dans `ALLOWED_TRANSITIONS` (la spec ne dit pas comment en sortir).
- Pas d'échéance fixée.

## Où on en est (5 déc)
- `main` : spec seule. Branche `chef/structure-equipes` (PR à fusionner) : `CLAUDE.md` refait, 7 briefs,
  7 agents, contrats `diagbase/core/contracts.py` + tests, `pyproject.toml` (ruff, mypy strict, pytest),
  garde « pas de réseau » dans `tests/conftest.py`, CI `.github/workflows/tests.yml`. 8 tests passent.
- Prochaine étape : fusion, puis lancement du **lot 1**.

## Journal
- 5 déc : structure du calendrier transposée ; issue #1 « Questions pour Alexandre » créée.
- 5 déc : Alexandre remplace HTMX par React + TS et garde SQLAlchemy ; CLAUDE.md, briefs Interface/Données/Qualité et CI mis à jour.
