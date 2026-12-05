# Contribuer à DiagBase

Les règles complètes sont dans [`CLAUDE.md`](CLAUDE.md), qui fait foi ; le guide de reprise est
[`docs/REPRISE.md`](docs/REPRISE.md). Ce fichier en est l'aide-mémoire.

## Routine d'une tâche

1. Lire le brief de son équipe (`docs/agents/<équipe>.md`) et les issues ouvertes.
2. Copie de travail et branche dédiées :

   ```bash
   git worktree add ../wt-<equipe> -b <equipe>/<tache> origin/main
   ```

   Identité git d'Alexandre dans chaque copie de travail (règle 7 de `CLAUDE.md`) :

   ```bash
   git config user.name "Alexandre PERET" && git config user.email "79921877+Elysios05@users.noreply.github.com"
   ```

3. Ne modifier **que les fichiers de son équipe** ; pour le reste, une issue au chef. Ne jamais
   utiliser `git stash` (commit temporaire à la place).
4. Écrire le code **et ses tests** : sans appel réseau (IA en mode mock), nouveaux tests dans
   `tests/<équipe>/`.
5. Avant d'ouvrir la PR :

   ```bash
   make verifier
   ```

   et, si l'on touche au SQL, aux migrations ou à l'interface :

   ```bash
   make tests-pg
   ```

   ```bash
   make e2e
   ```

6. Commit en Conventional Commits, **message en français à l'impératif**
   (`feat(revue): ajoute le brouillon de revue`). **Aucune mention de Claude** dans les commits,
   PR, issues ou commentaires.
7. Pull request vers `main` : ce qui change, tests ajoutés, captures s'il y a de l'interface,
   ce qui reste. Mettre à jour et commiter le Journal de son brief.

## Conventions de code

- Python 3.12, typé (`mypy` sur `diagbase/`), formaté par `ruff format`, lignes de
  100 caractères ; code et commentaires techniques en anglais, textes affichés en français.
- Chaque route déclare son rôle (`Depends(lecteur | relecteur | admin | publique)`).
- Les changements d'état passent par `pipeline.states.transition()`.
- Une nouvelle colonne ou table → migration Alembic (`make migration M="…"`), testée en montée et
  en descente sur SQLite et PostgreSQL.
- Un nouveau type de diagnostic → recette du
  [guide développeur](docs/guide-developpeur.md#ajouter-un-type-de-diagnostic) (le référentiel
  est un contrat partagé : issue au chef d'abord).
- Toute nouvelle variable d'environnement → `diagbase/config.py`, `.env.example` et le guide
  développeur.

## Données

Uniquement synthétiques, produites par `scripts/generer_demo.py`. Jamais de vrai rapport, de
vraie adresse, de vrai numéro de certification ni de nom d'entreprise réelle, même dans un test
ou une capture.

## Documentation

Dans la même PR : le guide concerné, `docs/ETAT.md` si l'état change, `docs/BACKLOG.md` quand
un sujet est fait ou découvert. Les chiffres publiés (`docs/resultats.md`, captures) se
régénèrent avec `make benchmark` et `make captures`, jamais à la main.
