# DiagBase

Base interrogeable des **diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz, termites, ERP,
Carrez) extraits automatiquement de rapports **PDF ou Word** par IA, avec contrôle qualité, revue humaine qui
**apprend**, et questions en français traduites en SQL en lecture seule.

> Répondre en 30 secondes à « ce bien a-t-il déjà été diagnostiqué pour X, avec quel résultat,
> et est-ce encore valide ? » — sans jamais inventer un résultat absent du document.

![Tableau de bord](docs/captures/react/tableau-complet-bureau.png)

## Lancer la démo

```bash
git clone https://github.com/elysios05/diagbase.git && cd diagbase
docker compose up --build
```

Puis ouvrir <http://localhost:8000> (comptes `lecteur`, `relecteur`, `admin` ; mot de passe =
identifiant). Aucune clé d'API n'est nécessaire : l'IA tourne en mode **mock** déterministe. Le worker
dépose 200 rapports fictifs et les traite sous vos yeux ; la file de revue se remplit en quelques minutes.
Pas-à-pas et erreurs fréquentes : [docs/qa/docker.md](docs/qa/docker.md). Sans Docker : voir le
[guide développeur](docs/guide-developpeur.md).

## Ce que fait DiagBase

- **Dépôt** par l'interface web, l'API ou un dossier surveillé ; PDF texte, PDF scannés et Word (.docx).
  Un dossier de diagnostic technique (un seul PDF qui regroupe plusieurs diagnostics d'un bien) est découpé
  au dépôt, qu'il soit en texte ou scanné : un rapport par diagnostic, rattaché à son dossier et à ses pages.
  Doublons détectés par empreinte ; fichiers de plus de 50 Mo refusés avec un message clair.
- **Pipeline à états** avec deux compteurs de reprise distincts (structure / données), workers en base
  (`SELECT … FOR UPDATE SKIP LOCKED`) idempotents, watchdog, alerte si un worker se tait, journal de chaque
  transition et bouton « Relancer » pour les rapports en erreur.
- **Extraction IA routée par type** : schéma Pydantic propre à chaque type de diagnostic, règles absolues
  (`null` si absent, aucun verdict déduit, nombres recopiés avec leur unité d'origine, extrait justificatif
  exact). OCR tesseract en repli pour les scans, page penchée redressée avant lecture ; un verdict illisible
  n'est jamais deviné : il est laissé vide et le rapport part en revue avec l'alerte « verdict illisible ».
  Lecture Docling en option (extra `.[layout]`, non activée par défaut).
  Fournisseur configurable via litellm, ou mode mock sans clé.
- **Moteur qualité** : score pondéré expliqué critère par critère, concordance avec une base de référence,
  erreurs bloquantes, alerte de dérive quand le score moyen d'un type ou d'un diagnostiqueur baisse.
- **Revue guidée** : la page du document s'affiche avec la zone de chaque valeur encadrée, et chaque champ a
  un niveau de confiance (sûr, à vérifier, douteux) avec sa raison ; le plus douteux est montré d'abord.
- **Revue qui apprend** : quatre décisions par désaccord ; une variante validée devient un alias qui corrige
  les rapports suivants (« N autres rapports corrigés grâce à votre décision »). File triée par impact puis
  ancienneté, motif obligatoire pour les cas risqués.

  ![Écran de revue : variante mémorisée](docs/captures/react/revue-resultat-bureau.png)

- **Questions en français → SQL** sur une vue unique : garde-fou sqlglot (un seul `SELECT`), rôle
  PostgreSQL en lecture seule avec délai maximal, colonnes en français, signalement des champs vides,
  SQL affiché, export CSV / Excel avec provenance, et un mode expert à filtres sans IA.

  ![Questions en français](docs/captures/react/questions-reponse-bureau.png)

- **Administration** : rôles vérifiés côté serveur (un test échoue si une route n'en déclare pas), comptes,
  fusion des doublons de diagnostiqueurs (annulable), réglages, sauvegarde / restauration, purge du journal
  (conservé un an), visite guidée à la première connexion.

## Résultats mesurés

Sur 200 rapports de démonstration — 150 PDF texte, 20 PDF scannés, 30 Word — et 10 dossiers multi-diagnostics, avec l'IA en mode mock
([détail](docs/resultats.md), `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20`) :

| Mesure | Valeur |
|---|---|
| Champs extraits exacts : PDF texte / scannés / Word | 100 % / 98,8 % / 100 % |
| Valeurs retrouvées dans la page : PDF texte / scannés | 100 % / 95,8 % |
| Verdicts faux, y compris sur 20 scans abîmés (penchés, bruités, basse résolution) | 0 |
| Sorties conformes au schéma | 200 / 200 |
| Versés sans intervention humaine | 78 % (155 / 200) |
| Interventions humaines économisées par les alias | 33 |
| Coût IA estimé par rapport, reprises comprises | ≈ 1,3 centime |
| Dossiers multi-diagnostics découpés exactement (type + pages) | 10 / 10 (33 diagnostics) |

**Limites, à lire avant de juger ces chiffres :**

- Les documents sont générés par le dépôt : leur mise en page est plus régulière que celle de vrais rapports.
- Sur des scans très bruités, la lecture reste faible (≈ 46 % de champs exacts) : aucun verdict faux, mais
  beaucoup de rapports partent en revue.
- En mode mock, l'« IA » est un lecteur déterministe ; la mesure avec un vrai modèle
  (`python -m diagbase.extraction.mesure_reelle`, plafond de dépense configurable) reste à publier.
- Le coût est une estimation à partir du prompt réellement construit et d'un prix par million de jetons.

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/guide-utilisateur.md) | déposer, relire, interroger, administrer |
| [Guide développeur](docs/guide-developpeur.md) | installer, configurer, tester, étendre |
| [Architecture](docs/architecture.md) | schémas (Mermaid) : composants, machine à états, boucle d'apprentissage, données |
| [Modèle de données](docs/modele.md) | tables, vues, migrations |
| [Choix techniques et compromis](docs/choix-techniques.md) | pourquoi deux compteurs, des alias, du SQL en lecture seule… |
| [Résultats du benchmark](docs/resultats.md) | précision, validation automatique, alias, coût |
| [Lancer avec Docker](docs/qa/docker.md) | démarrage pas à pas et dépannage |
| [État du projet](docs/ETAT.md) | ce qui marche, ce qui reste |
| [Spécification](docs/SPEC.md) | référence fonctionnelle |

## Pile technique

Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 (SQLite pour le développement et les tests) ·
Pydantic v2 · litellm · pdfplumber, pypdfium2, tesseract, python-docx · sqlglot ·
React 19 + TypeScript + Vite (servi sous `/app/`) · pytest, Vitest, Playwright · ruff, mypy, oxlint ·
Docker Compose · GitHub Actions (tests, interface, parcours navigateur, démarrage Docker complet).

Plus de 1 120 tests Python et 110 tests d'interface ; couverture du cœur ≈ 98 %.

Toutes les données sont **100 % synthétiques**, produites par `scripts/generer_demo.py` : villes, rues,
cabinets, personnes et numéros de certification sont inventés.
