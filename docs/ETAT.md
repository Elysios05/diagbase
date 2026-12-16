# État du projet

Photographie au 12 décembre 2026. Pour lancer la démo, voir le [README](../README.md#lancer-la-démo).

## Ce qui marche

| Domaine | Ce qui est livré | Où |
|---|---|---|
| Dépôt | interface, API, dossier surveillé ; PDF texte, scans, Word ; doublons par empreinte ; 50 Mo au plus | `diagbase/pipeline/depot.py` |
| Dossiers multi-diagnostics | découpage au dépôt (texte et scan, haut de page redressé) ; un rapport par diagnostic, rattaché à sa liasse et à ses pages | `diagbase/extraction/decoupage.py` |
| Pipeline | machine à états, deux compteurs de reprise, workers en base, watchdog, alerte si un worker se tait, relance, reclassement | `diagbase/pipeline/` |
| Extraction | schéma par type (8 types), mock déterministe ou litellm, OCR tesseract en repli avec redressement, verdict illisible → revue ; Docling en option | `diagbase/extraction/` |
| Localisation et confiance | position de chaque valeur dans la page (`Rapport.positions`) ; confiance par champ (sûre, à vérifier, douteuse) calculée à la demande | `extraction/localisation.py`, `quality/confiance.py` |
| Moteur qualité | score pondéré expliqué, base de référence, erreurs bloquantes, dérive des scores | `diagbase/quality/` |
| Revue | désaccords à arbitrer, alias et propagation, file par impact, verrou, brouillon, validation forcée motivée, rejet | `diagbase/review/` |
| Historique des valeurs | une ligne par changement de valeur, jamais modifiée ni supprimée | `diagbase/historique.py` |
| Questions | français → SQL sur une vue, garde-fou sqlglot, rôle lecture seule, export CSV / Excel, mode expert, suggestions, retours | `diagbase/nlsql/` |
| Assistant | aiguillage aide / documents / SQL, réponses uniquement sourcées, phrases sans citation retirées | `diagbase/assistant/` |
| Recherche plein texte | passages des documents indexés à chaque extraction (PostgreSQL ou SQLite FTS5) | `diagbase/passages.py` |
| Interface | React 19 + TypeScript : tableau de bord, dépôt, suivi, fiche, revue, questions, assistant, administration, compte, aide « ? », visite guidée | `web/` |
| Administration | comptes et mots de passe, rôles vérifiés côté serveur, alias, fusions annulables, réglages, sauvegarde / restauration, purge du journal | `diagbase/api/`, `comptes.py`, `fusions.py`, `sauvegarde.py` |
| Exploitation | Docker Compose (application + worker + PostgreSQL 16), démo chargée au démarrage | `docker-compose.yml`, `docker/` |

Vérifications (12 déc., copie de travail de la branche de publication) :

- `pytest` : 1 322 tests passés, 11 sautés (PostgreSQL ou Docling absents), 3 parcours navigateur
  exclus par défaut (`pytest -m e2e tests/e2e`) ; 1 336 tests Python au total.
- Interface : 151 tests Vitest passés (20 fichiers).
- Benchmark (mode mock, 200 documents) : voir [résultats](resultats.md) et le résumé du README.
- Empreintes de non-régression (`tests/qualite/empreintes.json`) : messages envoyés à l'IA, schémas, vue,
  OpenAPI, sorties mock et traduction des questions sont figés par des tests.

## Ce qui n'est pas vérifié

- **Mode IA réel** : aucune mesure publiée avec un vrai modèle (`python scripts/benchmark.py --reel`).
- **Docling** : branché en option (extra `.[layout]`), jamais mesuré.
- **CI GitHub** : les workflows (`ci.yml`, `docker.yml`) existent, mais les dernières exécutions n'ont pas
  démarré (blocage de facturation du compte) ; les vérifications ont été faites en local.
- **Docker sur un poste personnel** : validé par le workflow `docker.yml` quand il tournait, pas encore sur le
  poste de l'auteur.

## Ce qui reste

- **Architecture en domaines** ([conception](domaines.md)) : phase 1 « rangement » (l'immobilier derrière un
  contrat de domaine, sans changement de comportement), puis trois domaines vitrines (factures fournisseurs,
  contrôles techniques automobiles, baux de location).
- **Extraction** : alerter aussi quand un verdict simple manque sur un scan ; mieux lire les scans très bruités
  (46,3 % de champs exacts).
- **Données** : contraintes de cohérence et index mesurés ; recherche par le sens en option.
- **Questions** : ne pas journaliser les questions d'un visiteur anonyme.
- **Limites connues** : données 100 % synthétiques ; pas de SSO (l'en-tête `X-Utilisateur` de confiance est
  prévu pour un proxy authentifiant) ; aucune notification hors de l'application (le compteur « à relire »
  seulement) ; le relecteur simulé du benchmark ne se trompe jamais.

## Organisation du travail

Le projet est mené par un chef de projet et sept équipes d'agents (Claude Code), une issue GitHub par tâche et
une pull request par issue, relue et fusionnée par le chef. Règles : [`CLAUDE.md`](../CLAUDE.md) ; briefs et
journaux : [`docs/agents/`](agents/) ; décisions de l'auteur : [`docs/agents/chef.md`](agents/chef.md).
