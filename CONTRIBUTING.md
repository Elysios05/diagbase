# Contribuer à DiagBase

Merci de votre intérêt ! DiagBase est un projet personnel, ouvert aux retours et aux contributions.

## Comment ce projet a été construit

DiagBase a été développé avec des **agents IA** (Claude Code), organisés comme une petite équipe :

- un **chef de projet** qui découpe le travail en issues, relit et fusionne les pull requests ;
- des **équipes spécialisées** (données, extraction, pipeline, contrôle, questions, interface, qualité), chacune
  limitée à ses propres fichiers ;
- des règles communes dans [`CLAUDE.md`](CLAUDE.md), un brief et un journal par équipe dans
  [`docs/agents/`](docs/agents/), et les définitions des agents dans [`.claude/agents/`](.claude/agents/).

Les décisions de produit (comportement de la revue, poids du score, textes de l'interface…) ont été prises par
l'auteur ; l'historique des issues et des pull requests montre ce fonctionnement de bout en bout.

## Avant d'ouvrir une pull request

```bash
uv venv .venv && uv pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest --cov && python scripts/check_coverage.py
cd web && npm ci && npm run lint && npm run build && npm test -- --run
```

- Toute fonctionnalité arrive **avec ses tests** ; aucun appel réseau réel dans les tests (l'IA est simulée).
- Les données restent **synthétiques** : aucun vrai diagnostic, aucune vraie adresse, aucun vrai numéro.
- Code et commentaires techniques en anglais ; documentation et interface en français.
- Commits en [Conventional Commits](https://www.conventionalcommits.org/fr/), message en français à l'impératif.
- Les empreintes de non-régression (`tests/qualite/`) ne se régénèrent que pour un changement de comportement
  voulu, expliqué dans la pull request.

## Signaler un problème

Ouvrez une issue avec le modèle « Bogue » ou « Idée ». Pour une faille de sécurité, voir [SECURITY.md](SECURITY.md).
