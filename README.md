# DiagBase

Base interrogeable des **diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz,
termites, état des risques et pollutions, mesurage Carrez)
extraits automatiquement de rapports PDF par IA, avec contrôle qualité, revue humaine qui
**apprend**, et questions en français traduites en SQL sécurisé.

> Répondre en 30 secondes à « ce bien a-t-il déjà été diagnostiqué pour X, avec quel résultat,
> et est-ce encore valide ? » — sans jamais inventer un résultat absent du document.

![Tableau de bord](docs/captures/tableau-de-bord.png)

## Lancer la démo

```bash
docker compose up --build
```

Puis ouvrir <http://localhost:8000> (comptes `lecteur`, `relecteur`, `admin` ; mot de passe =
identifiant). Le worker dépose les 200 PDF fictifs et les traite sous vos yeux : la file de
revue se remplit en quelques minutes. Sans Docker, voir le [guide développeur](docs/guide-developpeur.md).

## Ce que fait DiagBase

- **Pipeline à états** avec deux compteurs de reprise distincts (structure / données),
  workers idempotents, watchdog, journal de chaque transition ; dépôt par page web, API ou
  dossier surveillé.
- **Extraction IA routée par type** : schéma JSON Pydantic propre à chaque type, règles
  absolues (null si absent, aucun verdict déduit, nombres recopiés avec leur unité d'origine,
  extrait justificatif exact), OCR de repli pour les scans, fournisseur configurable (litellm)
  ou mode **mock** déterministe sans clé.
- **Moteur qualité** : score pondéré (poids = 100, vérifié au démarrage), concordance avec une
  base de référence, erreurs bloquantes, historique et dérive des scores.
- **Revue qui apprend** : quatre décisions par désaccord ; une variante mémorisée corrige les
  rapports suivants et l'écran annonce « N autres rapports corrigés grâce à votre décision ».

  ![Écran de revue](docs/captures/revue.png)

- **Questions en français → SQL** sur une vue unique, garde-fou sqlglot (SELECT seul), rôle
  PostgreSQL en lecture seule avec délai maximal, variantes d'écriture proposées avant tout
  élargissement, complétude du résultat, export CSV / Excel avec provenance, mode expert sans IA.

  ![Questions en français](docs/captures/recherche.png)

- **Rôles** vérifiés côté serveur (un test échoue si une route n'en déclare pas), tableau de
  bord, auto-test, doublons, standardisation, archivage, sauvegarde.

## Résultats mesurés

Sur les 200 PDF de démonstration ([détail](docs/resultats.md), `python scripts/benchmark.py`) :

| Mesure | Valeur |
|---|---|
| Champs extraits exacts, PDF texte / scannés | 100 % / 73,7 % |
| Versés sans intervention humaine | 67,5 % |
| Interventions humaines économisées par les alias | 52 sur 65 |
| Coût IA estimé par rapport, reprises comprises | 1,4 centime |

## Documentation

| Document | Pour |
|---|---|
| [**Reprendre le projet**](docs/REPRISE.md) | point d'entrée d'une équipe qui reprend : installer, vérifier, s'organiser, pièges |
| [Feuille de route](docs/BACKLOG.md) | travail restant, détaillé par équipe |
| [Contribuer](CONTRIBUTING.md) | routine d'une tâche, conventions |
| [Guide utilisateur](docs/guide-utilisateur.md) | déposer, réviser, interroger, administrer |
| [Guide développeur](docs/guide-developpeur.md) | installer, configurer, tester, étendre |
| [Architecture](docs/architecture.md) | schémas (Mermaid) : composants, machine à états, boucle d'apprentissage, données |
| [Choix techniques et compromis](docs/choix-techniques.md) | pourquoi deux compteurs, des alias, du SQL en lecture seule… |
| [Résultats du benchmark](docs/resultats.md) | précision, validation automatique, alias, coût |
| [État du projet](docs/ETAT.md) | ce qui marche, ce qui reste |
| [Spécification](docs/SPEC.md) | référence fonctionnelle |

## Pile technique

Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 (SQLite pour les tests) ·
Pydantic v2 · litellm · pdfplumber, pypdfium2, tesseract · sqlglot · Jinja2 + HTMX ·
pytest, Playwright · ruff, mypy · Docker Compose · GitHub Actions.

Toutes les données sont **100 % synthétiques**, produites par `scripts/generer_demo.py` :
villes, rues, cabinets, personnes et numéros de certification sont inventés.
