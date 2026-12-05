# État du projet

## Lancer la démo en 2 commandes

```bash
git clone https://github.com/Elysios05/diagbase.git && cd diagbase
```

```bash
docker compose up --build
```

Ouvrir <http://localhost:8000> ; comptes `lecteur`, `relecteur`, `admin` (mot de passe =
identifiant). Le worker dépose les 200 PDF fictifs et les traite : la file se remplit en
quelques minutes (le tableau de bord se met à jour).

Sans Docker (Python 3.12 et tesseract installés ; voir [REPRISE](REPRISE.md)) :

```bash
make installer && make demo
```

```bash
make serveur
```

## Ce qui marche

Les 13 étapes demandées sont livrées (5–16 nov), chacune dans un commit, tests compris.

| Étape | État | Où |
|---|---|---|
| 1. Socle (FastAPI, SQLAlchemy 2, Alembic, config, ruff, mypy, pytest, CI) | fait | `diagbase/`, `alembic/`, `.github/workflows/ci.yml` |
| 2. Générateur de 200 PDF fictifs, 4 cabinets, scans, erreurs, référence, vérité terrain | fait | `diagbase/demo/`, `scripts/generer_demo.py` |
| 3. Modèle de données, référentiel des types, clé d'identité | fait | `diagbase/models.py`, `referentiel.py`, migrations 0001-0002 |
| 4. Pipeline à états, deux compteurs, watchdog, journal, dépôt API + dossier | fait | `diagbase/pipeline/` |
| 5. Extraction IA par type, litellm, mock déterministe, OCR de repli | fait | `diagbase/extraction/` |
| 6. Moteur qualité (poids = 100 vérifiés), historisation | fait | `diagbase/quality/` |
| 7. Revue qui apprend, transaction, propagation, « N autres rapports corrigés » | fait | `diagbase/review/` |
| 8. Langage naturel → SQL : vue, dictionnaire, garde-fou, rôle lecture seule, export, expert | fait | `diagbase/nlsql/` |
| 9. Rôles + test par endpoint | fait | `diagbase/auth.py`, `tests/test_roles.py` |
| 10. Interface web | fait | `diagbase/web/` |
| 11. Benchmark | fait (mode mock) | `scripts/benchmark.py`, [résultats](resultats.md) |
| 12. Test de bout en bout Playwright | fait | `tests/e2e/` |
| 13. Documentation | fait | `README.md`, `docs/` |

Améliorations livrées après la commande initiale :

| Amélioration | Où |
|---|---|
| Comptes : création, désactivation, réinitialisation et changement de mot de passe, mot de passe provisoire, dernier administrateur protégé ; comptes de démo désormais opt-in (`DIAGBASE_DEMO_ACCOUNTS`) et commande `diagbase creer-compte` | `diagbase/comptes.py`, migration 0003 |
| Types : termites dans la démo, état des risques et pollutions (ERP), mesurage Carrez | `referentiel.py`, `extraction/`, `demo/`, migration 0004 |
| OCR : grilles scannées lues par colonnes, codes et bordures OCR tolérés (62,7 % → 86,7 % de champs exacts sur les scans) | `extraction/pdftext.py`, `extraction/heuristique.py` |
| Passation : `Makefile`, `.env.example` complet, [guide de reprise](REPRISE.md), [feuille de route](BACKLOG.md), [CONTRIBUTING](../CONTRIBUTING.md) | racine, `docs/` |

## Vérifications

Sur une machine neuve, en suivant [REPRISE](REPRISE.md) :

- `make verifier` : **538 tests verts** (2 ignorés), ruff et mypy sans erreur, couverture
  94 % au total et **97 % sur le cœur** (pipeline, qualité, revue, garde-fou SQL ; seuil 80 %).
- `make tests-pg` sur PostgreSQL 16 : le rôle `diagbase_lecture` lit la vue mais ni la table
  `rapports` ni une écriture ; `statement_timeout` coupe une requête lente.
- `make e2e` : parcours complet dans Chromium (dépôt → extraction → revue avec alias →
  propagation → question → export).
- Migrations 0001 à 0004 montées et descendues sur PostgreSQL 16 et SQLite.
- CI GitHub Actions verte (jobs `lint-test` avec PostgreSQL et `e2e`).
- Benchmark publié ([résultats](resultats.md), 200 PDF, mode mock) : 100 % des champs exacts
  sur les PDF texte, 67,5 % de validation automatique, 52 interventions humaines économisées
  sur 65 par les alias, 1,42 centime par rapport. **Ces chiffres datent d'avant l'ajout des
  types ERP / Carrez / termites et de la lecture OCR des grilles** : à régénérer
  (`make benchmark`, voir la feuille de route).

Les leçons tirées d'un système comparable (dossier de référence lu en lecture seule, rien n'en
a été repris) ont été intégrées : qualité « fail-closed », validité inconnue distincte de
valide, valeurs sentinelles hors des clés, alias transitifs sans cycle, propagation bornée
par identifiants, triage par cause, validation forcée motivée, rejeu du SQL conservé, variantes
proposées avant élargissement, formules neutralisées à l'export, dernier administrateur
protégé, battement des workers. Voir [choix techniques](choix-techniques.md).

## Ce qui n'a pas pu être vérifié

- **Construction de l'image Docker** : dans l'environnement de développement, les builds
  Docker n'avaient pas d'accès réseau (apt et PyPI injoignables). `docker compose config` est
  valide et chaque commande des conteneurs a été exécutée nativement, mais
  `docker compose up --build` reste à valider sur une machine connectée.
- **Mode IA réel** : aucune clé d'API n'était disponible. Le fournisseur litellm est testé
  avec un appel simulé ; `make benchmark ARGS=--reel` mesurera un vrai modèle.

## Ce qui reste

L'ordre des lots est fixé par le chef dans `docs/agents/chef.md` ; le détail technique de chaque
sujet (quoi, où, critère de fin, équipe) est dans la [feuille de route](BACKLOG.md). En bref :
alertes et notifications aux relecteurs (P1), sauvegarde `pg_dump` avec rétention (P1),
annulation d'une fusion, brouillon de revue, standardisation étendue, benchmark avec un
relecteur faillible et régénération des résultats (P2), puis OCR, authentification externe,
recalcul des validités, vue d'activité et build Docker en CI (P3).

## Organisation du travail

Depuis le 5 décembre, le travail est organisé en sept équipes et un chef de projet (`CLAUDE.md`,
`.claude/agents/`, briefs et journaux dans `docs/agents/`). Le chef tient `docs/agents/chef.md` :
décisions, horizon, ordre de travail. La suite prévue : interface refaite en React + TypeScript,
score expliqué, notifications, documents Word, meilleur OCR. Pour reprendre : [REPRISE](REPRISE.md).
