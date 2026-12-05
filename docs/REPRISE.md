# Reprendre DiagBase

Point d'entrée d'une équipe — ou d'une session neuve — qui reprend le projet : quoi lire, comment
installer et vérifier, comment le code est organisé, comment on travaille, ce qui reste, et les
pièges déjà rencontrés. Toutes les commandes ont été exécutées sur une machine neuve (Ubuntu,
Python 3.12) avant d'être écrites ici.

## 1. Lire dans cet ordre

1. [`CLAUDE.md`](../CLAUDE.md) — règles non négociables, équipes et fichiers de chacune, contrats
   partagés, façon de travailler (branches, PR, issues, journal). **Fait foi.**
2. [`docs/SPEC.md`](SPEC.md) — spécification fonctionnelle de référence.
3. [`docs/agents/chef.md`](agents/chef.md) — décisions d'Alexandre, horizon, ordre des lots ;
   puis le brief de **votre** équipe dans `docs/agents/<équipe>.md` (avec son Journal).
4. [`docs/ETAT.md`](ETAT.md) — ce qui marche, ce qui n'a pas pu être vérifié.
5. [`docs/architecture.md`](architecture.md) — composants, machine à états, boucle
   d'apprentissage, modèle de données (schémas Mermaid).
6. [`docs/choix-techniques.md`](choix-techniques.md) — pourquoi le code est comme il est (à lire
   avant de « simplifier » quoi que ce soit).
7. [`docs/BACKLOG.md`](BACKLOG.md) — détail technique du travail restant, par équipe.
8. [`CONTRIBUTING.md`](../CONTRIBUTING.md), [`docs/guide-developpeur.md`](guide-developpeur.md),
   [`docs/guide-utilisateur.md`](guide-utilisateur.md) — références.

## 2. Installer et vérifier (≈ 10 minutes)

Pré-requis : Python 3.12, `tesseract-ocr` et `tesseract-ocr-fra`, Docker (PostgreSQL et démo
complète).

```bash
git clone https://github.com/Elysios05/diagbase.git && cd diagbase
```

```bash
sudo apt-get install -y tesseract-ocr tesseract-ocr-fra
```

```bash
make installer
```

```bash
make verifier
```

`make verifier` lance ruff, mypy, les tests avec couverture et le contrôle du seuil sur le cœur.
État attendu : **538 tests verts (2 ignorés), 94 % de couverture totale, 97 % sur le cœur.**
Puis les tests qui demandent des services :

```bash
make pg
```

```bash
make tests-pg
```

```bash
make e2e
```

La CI GitHub Actions (`.github/workflows/ci.yml`) fait la même chose : job `lint-test` avec un
service PostgreSQL 16, puis job `e2e` avec Chromium. `make aide` liste toutes les commandes.

Une équipe travaille dans sa propre copie de travail (voir `CLAUDE.md` et `docs/agents/chef.md`) :

```bash
git worktree add ../wt-<equipe> -b <equipe>/<tache> origin/main
```

## 3. Voir l'application

```bash
make docker
```

Démo complète sur <http://localhost:8000> (PostgreSQL, application, worker ; comptes de démo
`lecteur`, `relecteur`, `admin`, mot de passe = identifiant). Sans Docker :

```bash
make demo
```

```bash
make serveur
```

## 4. Carte du dépôt

L'équipe propriétaire de chaque fichier est dans le tableau « Équipes et dossiers » de
`CLAUDE.md`.

| Chemin | Contenu | Points d'entrée |
|---|---|---|
| `diagbase/pipeline/` | machine à états, workers, dépôt, versement | `states.transition()`, `workers.run_once()`, `depot.deposit()`, `versement.commit_extraction()` |
| `diagbase/extraction/` | texte PDF + OCR, détection du type, prompts, fournisseurs IA, extracteur mock | `service.run_extraction()`, `schemas.parse_extraction()` |
| `diagbase/quality/` | score pondéré, référence, alias | `engine.evaluate()`, `aliases.apply_aliases()` |
| `diagbase/review/` | revue, propagation, triage, validation forcée | `service.apply_decisions()` |
| `diagbase/nlsql/` | question → SQL, garde-fou, exécution lecture seule, variantes, export, mode expert | `service.ask()`, `guard.check_sql()` |
| `diagbase/comptes.py`, `auth.py`, `security.py` | comptes, rôles, sessions | `auth.require_role()` |
| `diagbase/ops.py` | tableau de bord, auto-test, doublons, fusion, standardisation, sauvegarde | |
| `diagbase/api/`, `diagbase/web/` | API JSON (gardée), pages Jinja2 + HTMX (à remplacer par `web/` en React) | `main.create_app()` |
| `diagbase/demo/` | générateur des PDF fictifs et de la vérité terrain | `generator.generate()` |
| `diagbase/benchmark.py` | mesure de bout en bout | `scripts/benchmark.py` |
| `diagbase/referentiel.py`, `models.py`, `views.py` | types de diagnostic, tables, vue interrogeable | |
| `alembic/versions/` | migrations 0001 à 0004 | |
| `tests/` | tests existants à plat ; les nouveaux vont dans `tests/<équipe>/` ; `tests/e2e/` navigateur | |
| `data/reference/` | base de référence CSV de démo (fictive) | |
| `docker/`, `docker-compose.yml`, `Dockerfile` | démo conteneurisée | |
| `.claude/agents/`, `docs/agents/` | définitions des équipes, briefs et journaux | |

## 5. Comment on travaille (résumé de `CLAUDE.md`)

- **Une branche par tâche** `<équipe>/<tâche>`, **pull request vers `main`**, relue et fusionnée
  par le chef. Jamais de commit direct sur `main`, jamais de `git stash`.
- **Chaque équipe ne modifie que ses fichiers.** Changer un contrat partagé (`schemas.py`,
  `referentiel.py`, `models.py`, `states.py`) passe par une issue au chef.
- **Parler au chef = ouvrir une issue GitHub** préfixée `[<équipe>]` ; questions pour Alexandre
  dans l'issue #1.
- **Aucune mention de Claude** dans git ni sur GitHub ; auteur des commits « Alexandre PERET »
  (adresse noreply GitHub, voir `CLAUDE.md` règle 7).
- **Journal** de l'équipe à jour et commité à la fin de chaque tâche.
- **Tests** avec chaque fonctionnalité, sans appel réseau (IA en mock, `litellm.completion`
  simulé). Avant une PR : `make verifier`, plus `make tests-pg` et `make e2e` si vous touchez au
  SQL, aux migrations ou à l'interface.

Règles techniques qui ne se voient pas à la première lecture :

- **Fiabilité d'abord** : l'IA ne déduit jamais un verdict ; un désaccord d'identité avec la
  référence est bloquant ; une référence absente ne vaut jamais un score parfait.
- **Rôles** : chaque route déclare `Depends(lecteur | relecteur | admin | publique)` ;
  `tests/test_roles.py` échoue sinon.
- **États** : tout changement passe par `pipeline.states.transition()` ; un worker réclame son
  rapport par compare-and-set.
- **Vue** : `v_diagnostics_complets` est versionnée (`views.VIEW_VERSION`) ; une migration qui la
  change appelle `create_views(conn, version=N)` puis `create_readonly_role()`. Ne jamais
  recréer la vue « avec le code courant » dans une ancienne migration.
- **SQL généré** : il ne lit que la vue, passe par `guard.check_sql()` et s'exécute avec la
  connexion en lecture seule.

## 6. Avant une mise en production

| À faire | Comment |
|---|---|
| Changer la clé de session | `DIAGBASE_SECRET_KEY` |
| Ne pas créer les comptes de démo | `DIAGBASE_DEMO_ACCOUNTS=false` (défaut ; la démo Docker et `make demo` l'activent) |
| Créer le premier administrateur | `diagbase creer-compte --login … --nom … --role admin` (mot de passe demandé, à changer à la première connexion) |
| Mot de passe du rôle lecture seule | `DIAGBASE_READONLY_PASSWORD` avant la première migration, puis `DIAGBASE_READONLY_DATABASE_URL` |
| Workers à part | `diagbase worker` (un ou plusieurs processus) ; `DIAGBASE_EMBEDDED_WORKER=false` |
| Ne pas déposer la démo | ne pas utiliser `docker/worker.sh` (qui dépose les 200 PDF fictifs) mais `diagbase worker` |
| Vrai modèle d'IA | `DIAGBASE_AI_PROVIDER=litellm`, `DIAGBASE_AI_MODEL`, clé du fournisseur ; mesurer avec `make benchmark ARGS=--reel` |
| Sauvegardes | `pg_dump` (la sauvegarde JSON de l'administration ne suffit pas) |
| Migrations | `diagbase init` (applique `alembic upgrade head`, idempotent) à chaque déploiement |

Toutes les variables sont décrites dans [`.env.example`](../.env.example).

## 7. Pièges déjà rencontrés

| Symptôme | Cause | Ce qui est en place |
|---|---|---|
| OCR qui prend des minutes par page avec plusieurs workers | tesseract multithreadé ; les processus s'étouffent | `OMP_THREAD_LIMIT=1` et délai de 60 s par mode dans `extraction/pdftext.py` |
| Reprises qui refont l'OCR | — | texte mis en cache à côté du PDF (`*.texte.<mode>.json`) |
| `docker compose build` échoue sur `apt-get` | le build a besoin d'un accès réseau (apt, PyPI) | construire sur une machine connectée |
| Une route `/revue/lot` interprétée comme `/revue/{id}` | ordre des routes FastAPI | paramètres typés `{rapport_id:int}` dans `web/pages.py` |
| Test qui ne trouve pas un texte avec apostrophe dans une page | Jinja échappe `'` en `&#39;` | chercher un fragment sans apostrophe |
| Test « anonyme » qui ne l'est pas | `TestClient` garde les cookies | `client.cookies.clear()` |
| Clic sur « Se connecter » qui déconnecte (Playwright) | le bandeau a un bouton « Se déconnecter » | cibler `form[action='/connexion'] button` |
| Pré-filtre SQL de la propagation qui rate des accents | SQLite stocke le JSON échappé en ASCII | pré-filtre sur le plus long mot ASCII, contrôle exact ensuite en Python |
| Ancienne migration cassée après un changement de la vue | la migration recréait la vue avec le code courant | vue versionnée (`create_views(conn, version=N)`) |
| Les reprises « données » du mode mock ne changent rien | l'extracteur mock est déterministe | documenté ; avec un vrai modèle la température augmente à chaque reprise |
| Chromium introuvable pour les tests e2e | navigateur non installé | `make installer` (`playwright install chromium`) ou `PLAYWRIGHT_CHROMIUM_EXECUTABLE` |
| Travail perdu entre deux sessions | une session dans le cloud perd ce qui n'est pas poussé | commiter et pousser à chaque étape propre (c'est arrivé : voir « Alertes » dans le BACKLOG) |

## 8. Historique

- 5–16 nov : construction des 13 étapes de la spécification, puis comptes, types ERP / Carrez /
  termites et lecture OCR des grilles (`docs/ETAT.md`).
- 5 déc : reprise en équipes sur `main`, historique réécrit sans mention de Claude, décisions
  consignées dans `docs/agents/chef.md` et `docs/agents/historique-chef.md`.
- La branche distante `reference-stage` contient le travail de stage d'Alexandre. Elle ne doit
  **jamais** être fusionnée ni copiée ; seul le chef la lit, pour l'horizon (`CLAUDE.md`).
