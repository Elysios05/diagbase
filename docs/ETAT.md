# État du projet

## Lancer la démo en 2 commandes

```bash
git clone https://github.com/elysios05/diagbase.git && cd diagbase
```

```bash
docker compose up --build
```

Ouvrir <http://localhost:8000> ; comptes `lecteur`, `relecteur`, `admin` (mot de passe =
identifiant). Le worker dépose les 200 PDF fictifs et les traite : la file se remplit en
quelques minutes (le tableau de bord se met à jour).

Sans Docker (Python 3.12 et tesseract installés) :

```bash
pip install -e . && diagbase init && diagbase demo --n 200
```

```bash
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app
```

## Ce qui marche

Les 13 étapes demandées sont livrées, chacune dans un commit de la branche
`claude/zealous-thompson-cvopl9`, tests compris.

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

Vérifications faites dans cette session :

- 531 tests (hors e2e) passent ; le test e2e passe ; ruff et mypy sans erreur.
- Couverture : 94 % au total, **97 % sur le cœur** (pipeline, qualité, revue, garde-fou SQL),
  contrôlée par `scripts/check_coverage.py` (seuil 80 %).
- Migrations montées et descendues sur PostgreSQL 16 et SQLite ; le rôle `diagbase_lecture`
  lit la vue mais ni la table `rapports` ni une écriture ; `statement_timeout` coupe une
  requête lente (test marqué `postgres`).
- La séquence des conteneurs (migrations, dépôt de la démo, worker, serveur) a été rejouée sur
  un PostgreSQL local : questions exécutées sous le rôle lecture seule, tentative d'injection
  neutralisée en littéral.
- Benchmark (200 PDF, mode mock) : 100 % des champs exacts sur les PDF texte, 73,7 % sur les
  scans, 67,5 % de validation automatique, 52 interventions humaines économisées sur 65 par les
  alias, 1,42 centime par rapport.

Les leçons tirées d'un système comparable (dossier de référence lu en lecture seule, rien n'en
a été repris) ont été intégrées : qualité « fail-closed », validité inconnue distincte de
valide, valeurs sentinelles hors des clés, alias transitifs sans cycle, propagation bornée
par identifiants, triage par cause, validation forcée motivée, rejeu du SQL conservé, variantes
proposées avant élargissement, formules neutralisées à l'export, dernier administrateur
protégé, battement des workers. Voir [choix techniques](choix-techniques.md).

## Ce qui n'a pas pu être vérifié ici

- **Construction de l'image Docker** : dans cet environnement, les builds Docker n'ont pas
  d'accès réseau (apt et PyPI injoignables). `docker compose config` est valide et chaque
  commande des conteneurs a été exécutée nativement, mais `docker compose up --build` reste à
  valider sur un poste normal.
- **Mode IA réel** : aucune clé d'API n'était disponible. Le fournisseur litellm est testé
  avec un appel simulé ; `python scripts/benchmark.py --reel` mesurera un vrai modèle.

La CI GitHub Actions est verte sur la branche : job `lint-test` (ruff, mypy, tests avec un
service PostgreSQL 16, seuil de couverture du cœur) et job `e2e` (Playwright).

## Ce qui reste (pistes)

- **OCR** : 73,7 % des champs exacts sur les scans ; la séparation localisation / observation
  dans les grilles scannées est la principale source d'erreur. Un vrai modèle (ou la lecture
  des cases de tableau dans l'image) devrait faire mieux.
- **Comptes** : comptes de démonstration seulement (mot de passe = identifiant) ; pas de
  création de compte ni de changement de mot de passe dans l'interface (seul le rôle se
  change), pas de SSO (l'en-tête `X-Utilisateur` de confiance est prévu pour un proxy
  authentifiant).
- **Types** : termites est dans le référentiel et les schémas mais absent des données de
  démonstration ; ERP et surface Carrez ne sont pas implémentés.
- **Exploitation** : la dérive des scores et le battement des workers s'affichent mais
  n'envoient pas d'alerte ; sauvegarde en JSON seulement (utiliser aussi `pg_dump`) ; pas
  d'annulation d'une fusion de biens.
- **Revue** : pas de notification aux relecteurs, pas de brouillon de revue ; la
  standardisation est limitée à quatre champs (ville, type de bien, diagnostiqueur,
  organisme).
- **Benchmark** : le relecteur simulé ne se trompe jamais ; les reprises du mode mock sont
  déterministes.

## Organisation du travail

Sept sous-agents sont définis dans `.claude/agents/` (architecte, backend, ia-extraction,
qualite-donnees, frontend, qa, docs). Le générateur de données (étape 2) et la base du module
langage naturel → SQL (étape 8) ont été produits par des sous-agents en parallèle ; les autres
étapes ont été réalisées directement, après l'interruption des agents en cours.
