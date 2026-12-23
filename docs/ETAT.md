# État du projet

Photographie au 23 décembre 2026. Pour lancer la démo, voir le [README](../README.md#lancer-la-démo).

DiagBase est un moteur d'extraction de documents normés organisé en **domaines** : les diagnostics
immobiliers (domaine phare) et trois vitrines — factures fournisseurs, baux de location, contrôles techniques
automobiles. Conception et décisions : [domaines.md](domaines.md).

## Ce qui marche

| Partie | Ce qui est livré | Où |
|---|---|---|
| Domaines | contrat (`Domain`, `DocumentType`, `ListSpec`, `ViewSpec`, `ReferenceSpec`) et registre écrit à la main (`DOMAINES`, `get_domain`, `domain_of_type`, `all_types`) ; ce qu'un domaine fournit à chaque équipe est décrit dans le dossier de l'équipe (`ExtractionSpec`, `QualitySpec`, `CommitSpec`, `QuestionSpec`, `DemoSpec`, `BenchmarkSpec`) ; règle d'import testée | `diagbase/domaines/` |
| Immobilier | 8 types (DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez), liasses, fusions de doublons, administration des diagnostiqueurs | `diagbase/domaines/immobilier/` |
| Vitrines | factures (facture, avoir), baux (vide, meublé), contrôles techniques (périodique, contre-visite) : schémas, lecteur mock, contrôles, versement, tables et vue, questions, démo de 30 documents avec Word et scans | `diagbase/domaines/{factures,baux,controle_technique}/` |
| Dépôt | interface, API, dossier surveillé ; domaine détecté, ou choisi (paramètre `domaine`, sous-dossier `inbox/<domaine>/`) ; PDF texte, scans, Word ; doublons par empreinte ; 50 Mo au plus | `diagbase/pipeline/depot.py` |
| Dossiers multi-diagnostics | découpage au dépôt (texte et scan, haut de page redressé) ; un rapport par diagnostic, rattaché à sa liasse et à ses pages | `diagbase/extraction/decoupage.py` |
| Pipeline | machine à états, deux compteurs de reprise, workers en base, watchdog, alerte si un worker se tait, relance, reclassement, versement par le registre | `diagbase/pipeline/` |
| Extraction | schéma par type (14 types dans 4 domaines), mock déterministe ou litellm, OCR tesseract en repli avec redressement, verdict illisible → revue ; Docling en option | `diagbase/extraction/` |
| Localisation et confiance | position de chaque valeur dans la page (`Rapport.positions`) ; confiance par champ (sûre, à vérifier, douteuse) calculée à la demande | `extraction/localisation.py`, `quality/confiance.py` |
| Moteur qualité | score pondéré expliqué, contrôles du domaine appelés par un moteur générique, base de référence, erreurs bloquantes, dérive des scores | `diagbase/quality/` |
| Revue | désaccords à arbitrer, alias et propagation, file par impact, verrou, brouillon, validation forcée motivée, rejet | `diagbase/review/` |
| Historique des valeurs | une ligne par changement de valeur, jamais modifiée ni supprimée | `diagbase/historique.py` |
| Questions | français → SQL sur la vue du domaine, garde-fou sqlglot (une seule vue), rôle lecture seule, export CSV / Excel, mode expert, suggestions et retours par domaine (`requetes.domaine`) | `diagbase/nlsql/` |
| Assistant | aiguillage aide / documents / SQL, réponses uniquement sourcées, phrases sans citation retirées | `diagbase/assistant/` |
| Recherche plein texte | passages des documents indexés à chaque extraction (PostgreSQL ou SQLite FTS5) | `diagbase/passages.py` |
| API par domaine | `GET /api/domaines` (domaines, types, comptes) ; paramètre `domaine` sur les rapports, la revue, le tableau de bord et les questions ; détail générique d'après le schéma et les libellés | `diagbase/api/` |
| Interface | React 19 + TypeScript : sélecteur de domaine mémorisé dans l'en-tête, tableau de bord, dépôt, suivi, fiche, revue, questions, assistant, administration, compte, aide « ? », visite guidée | `web/` |
| Double lecture (option) | champs critiques lus deux fois, un désaccord part en revue ; désactivée par défaut | `diagbase/extraction/double_lecture.py` |
| Sans base de référence | contrôle de concordance retiré du score, mention « Non vérifié contre un registre », référence apprise des validations humaines | `diagbase/review/reference_apprise.py` |
| Réponse combinée et sens | SQL puis passages des documents retenus, sources citées ; vecteurs en option, actifs dans Docker | `diagbase/assistant/combinee.py`, `diagbase/vecteurs.py` |
| Sorties | exports CSV / Excel, webhooks signés, dépôt d'une archive .zip | `diagbase/api/export_listes.py`, `webhooks.py`, `diagbase/api/depot_lot.py` |
| Serveur MCP | outils pour un assistant IA, jetons personnels, stdio ou `/mcp` | `diagbase/mcp/`, [mcp.md](mcp.md) |
| Administration | comptes et mots de passe, rôles vérifiés côté serveur, alias, fusions annulables (immobilier), réglages, sauvegarde / restauration, purge du journal | `diagbase/api/`, `comptes.py`, `fusions.py`, `sauvegarde.py` |
| Exploitation | Docker Compose (application + worker + PostgreSQL 16), démo des 4 domaines chargée au démarrage | `docker-compose.yml`, `docker/` |

Vérifications (23 déc., `main` après #230) :

- 2 326 tests Python (dont 3 parcours navigateur exclus par défaut, `pytest -m e2e tests/e2e` ; les tests
  PostgreSQL sont sautés sans base) ; 177 tests Vitest.
- Benchmark (mode mock déterministe, 200 diagnostics et 30 documents par vitrine) : voir
  [résultats](resultats.md), tableau de synthèse en tête.
- Corpus de non-confusion (`tests/qualite/test_non_confusion.py`) : aucun document d'un domaine détecté dans
  un autre, cas difficiles compris (un bail qui cite le DPE et l'ERP annexés).
- Empreintes de non-régression (`tests/qualite/empreintes.json`) : messages envoyés à l'IA, schémas, vues,
  OpenAPI, sorties mock et traduction des questions sont figés par des tests.
- CI GitHub (`ci.yml`, `docker.yml`) : verte sur `main`.

## Ce qui n'est pas vérifié

- **Mode IA réel** : aucune mesure publiée avec un vrai modèle (`python scripts/benchmark.py --reel`).
- **Docling** : branché en option (extra `.[layout]`), jamais mesuré.
- **Docker sur un poste personnel** : validé par le workflow `docker.yml`, pas encore sur le poste de l'auteur
  (#45).

## Ce qui reste

- **Choix des vitrines à revoir avec l'auteur** : les règles tranchées par le chef pour les factures, les baux
  et les contrôles techniques (tout écart bloquant, règles simplifiées sans cas particuliers) sont listées dans
  [domaines.md](domaines.md) §5.
- **Benchmark** : le relecteur simulé ne tranche jamais un écart écrit, les documents concernés restent en
  revue (ils sont comptés à part dans la synthèse).
- **Extraction** : alerter aussi quand un verdict simple manque sur un scan ; mieux lire les scans très bruités
  (46,3 % de champs exacts en immobilier).
- **Interface** : indicateurs métier de l'accueil (classes DPE, montants, séries par jour) et pastilles coupées
  sur mobile (#231) ; deux lectures côte à côte en revue (#225).
- **Mesures avec de vrais modèles** : double lecture, recherche par le sens, réponse combinée.
- **Publication** : nettoyage du dépôt (#136).
- **Limites connues** : données 100 % synthétiques ; pas de SSO (l'en-tête `X-Utilisateur` de confiance est
  prévu pour un proxy authentifiant) ; notifications hors de l'application par webhook seulement ; le relecteur simulé du benchmark ne se trompe jamais.

## Organisation du travail

Le projet est mené par un chef de projet et sept équipes d'agents (Claude Code), une issue GitHub par tâche et
une pull request par issue, relue et fusionnée par le chef. Dans chaque dossier de domaine, chaque fichier
appartient à une équipe. Règles : [`CLAUDE.md`](../CLAUDE.md) ; briefs et journaux : [`docs/agents/`](agents/) ;
décisions de l'auteur : [`docs/agents/chef.md`](agents/chef.md).
