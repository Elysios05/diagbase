# DiagBase

Extraction automatique des **diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz…)
depuis des PDF vers une base PostgreSQL interrogeable en français.

- Pipeline IA à états avec reprises distinctes (structure / données)
- Moteur qualité pondéré contre une base de référence
- Revue humaine qui **apprend** : une correction répare tous les rapports similaires
- Questions en langage naturel → SQL en lecture seule, vérifié côté serveur
- Rôles, journal, tableau de bord, données de démo 100 % synthétiques

Spécification : [`docs/SPEC.md`](docs/SPEC.md). Organisation du travail : [`CLAUDE.md`](CLAUDE.md). Statut : en construction.
