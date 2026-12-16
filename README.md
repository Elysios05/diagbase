# DiagBase

[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab.svg)
![React 19 + TypeScript](https://img.shields.io/badge/React%2019-TypeScript-3178c6.svg)
![Tests](https://img.shields.io/badge/tests-1336%20Python%20%2B%20151%20Vitest-2e7d32.svg)

Base interrogeable des **diagnostics immobiliers** (DPE, amiante, plomb, électricité, gaz, termites, ERP,
Carrez) extraits automatiquement de rapports **PDF ou Word** par IA, avec contrôle qualité, revue humaine qui
**apprend**, et questions en français traduites en SQL en lecture seule.

> Répondre en 30 secondes à « ce bien a-t-il déjà été diagnostiqué pour X, avec quel résultat,
> et est-ce encore valide ? » — sans jamais inventer un résultat absent du document.

![Revue d'un rapport : chaque valeur est encadrée dans la page, avec sa confiance](docs/captures/react/zones-revue-bureau.png)

*Écran de revue : la valeur choisie est encadrée dans la page du document ; les champs sont triés du plus
douteux au plus sûr, chacun avec sa raison.*

## Lancer la démo

```bash
git clone https://github.com/Elysios05/diagbase.git && cd diagbase && docker compose up --build
```

Puis ouvrir <http://localhost:8000>. Comptes de démonstration : `lecteur`, `relecteur`, `admin` (mot de passe =
identifiant). Aucune clé d'API n'est nécessaire : l'IA tourne en mode **mock** déterministe. Le worker dépose
200 rapports fictifs et 5 dossiers multi-diagnostics, puis les traite sous vos yeux ; la file de revue se
remplit en quelques minutes. Pas-à-pas et dépannage : [docs/qa/docker.md](docs/qa/docker.md). Sans Docker :
[guide développeur](docs/guide-developpeur.md).

## Ce que fait DiagBase

- **Dépôt** par l'interface, l'API ou un dossier surveillé : PDF texte, PDF scannés (page penchée redressée
  avant l'OCR tesseract) et Word (.docx). Un dossier qui regroupe plusieurs diagnostics d'un bien dans un seul
  PDF est **découpé** au dépôt, en texte comme en scan : un rapport par diagnostic, rattaché à son dossier et à
  ses pages. Doublons détectés par empreinte ; fichiers de plus de 50 Mo refusés avec un message clair.
- **Pipeline à états** : workers en base (`SELECT … FOR UPDATE SKIP LOCKED`), deux compteurs de reprise
  (structure / données), watchdog, journal de chaque transition, bouton « Relancer ».
- **Extraction sans invention** : schéma Pydantic par type de diagnostic, `null` si la valeur est absente,
  aucun verdict déduit, extrait justificatif exact. Un verdict illisible n'est jamais deviné : il reste vide et
  le rapport part en revue avec l'alerte « verdict illisible ».
- **Localisation et confiance par champ** : chaque valeur est retrouvée là où elle est écrite dans la page et
  encadrée en revue ; chaque champ reçoit un niveau (sûre, à vérifier, douteuse) avec sa raison.
- **Moteur qualité** : score pondéré expliqué critère par critère, concordance avec une base de référence,
  erreurs bloquantes, alerte de dérive par type ou par cabinet.
- **Revue qui apprend** : une variante validée devient un **alias** qui corrige les rapports suivants
  (« N autres rapports corrigés grâce à votre décision ») ; file triée par impact, brouillon conservé.
- **Historique des valeurs** : toute valeur modifiée (revue, alias, fusion, nouvelle extraction) laisse une
  ligne ancienne → nouvelle valeur, avec sa source et son auteur ; rien n'est effacé.
- **Questions en français → SQL** sur une vue unique : garde-fou sqlglot (un seul `SELECT`), rôle PostgreSQL en
  lecture seule avec délai maximal, SQL affiché, champs vides signalés, export CSV / Excel, mode expert sans IA.
- **Assistant** : il aiguille chaque question vers le guide (aide), le texte des documents (passages cités,
  avec lien vers la page) ou le SQL ; il ne répond qu'à partir d'une source affichée, sinon il dit qu'il n'a
  rien trouvé. Avec une clé d'IA, une phrase sans citation valide est retirée de la réponse.
- **Recherche plein texte** dans les documents (PostgreSQL avec racines françaises et accents ignorés, SQLite FTS5 en dev).
- **Aide contextuelle « ? »** sur chaque écran (bouton ou touche `?`), et guide utilisateur servi par
  l'application.
- **Administration** : rôles vérifiés côté serveur (un test échoue si une route n'en déclare pas), comptes et
  mots de passe, alias, fusion annulable des doublons de biens et de diagnostiqueurs, réglages, sauvegarde /
  restauration, purge du journal.

| Assistant : passages cités | Questions en français → SQL |
|---|---|
| ![Assistant](docs/captures/react/assistant-documents-bureau.png) | ![Questions](docs/captures/react/questions-reponse-bureau.png) |

## Résultats mesurés

Sur 200 documents de démonstration (150 PDF texte, 20 PDF scannés, 30 Word), IA en mode mock
(`python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` ;
[détail](docs/resultats.md)) :

| Mesure | Valeur |
|---|---|
| Sorties d'extraction valides au schéma | 200 / 200 |
| Champs exacts : PDF texte / scannés (OCR) / Word | 100,0 % / 98,8 % / 100,0 % |
| Valeurs localisées dans la page : PDF texte / scannés | 100,0 % / 95,8 % |
| Versés sans intervention humaine | 155 / 200 (78 %) |
| Interventions humaines économisées par les alias | 33 (45 rapports en revue → 12 ouverts) |
| Coût IA estimé par rapport, reprises comprises | 1,25 cent de dollar |
| Dossiers multi-diagnostics découpés exactement (type + pages) | 10 / 10 (33 / 33 diagnostics) |
| Verdicts faux sur 20 scans abîmés (penchés, bruités, basse résolution) | 0 |

## Limites

- **Données synthétiques** : les documents sont produits par le générateur du dépôt ; leur mise en page est
  plus régulière que celle de vrais rapports, et le lecteur mock connaît le vocabulaire des quatre cabinets
  fictifs. Sa précision mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- **Mesure avec une vraie IA non publiée** : le fournisseur litellm est branché et testé avec un appel simulé ;
  `python scripts/benchmark.py --reel` mesurera un vrai modèle quand une clé sera fournie.
- **Scans très bruités** : 46,3 % de champs exacts seulement. Aucun verdict faux, mais beaucoup de rapports
  partent en revue.
- Le coût est une estimation (prompt réellement construit, prix configurable par million de jetons).

## Architecture

Une application FastAPI sert l'API JSON et l'interface React (`/app/`). Des workers séparés réclament les
rapports dans la base (pas de Redis) et les font passer par les états : dépôt → extraction (texte, OCR,
détection du type, IA, localisation) → moteur qualité → versement, ou revue humaine. Les questions ne lisent
qu'une vue, via un rôle PostgreSQL en lecture seule. Schémas Mermaid : [docs/architecture.md](docs/architecture.md).

**Pile technique** : Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 (SQLite en dev et
tests) · Pydantic v2 · litellm · pdfplumber, pypdfium2, tesseract, python-docx · sqlglot ·
React 19 + TypeScript (strict) + Vite · pytest, Vitest, Playwright · ruff, mypy, oxlint · Docker Compose ·
GitHub Actions.

**Tests** : 1 336 tests Python (dont 3 parcours navigateur Playwright ; les tests PostgreSQL sont sautés sans
base) et 151 tests Vitest pour l'interface. Aucun appel réseau dans les tests : l'IA y est simulée.

## Construit avec des agents IA

DiagBase a été développé avec **Claude Code**, organisé comme une petite équipe : un chef de projet et sept
équipes (données, extraction, pipeline, contrôle, questions, interface, qualité & CI), chacune propriétaire de
ses fichiers. Le travail passe par des issues GitHub : **une issue, une branche, une pull request**, relue et
fusionnée par le chef. Les règles communes sont dans [`CLAUDE.md`](CLAUDE.md), les briefs et journaux de
chaque équipe dans [`docs/agents/`](docs/agents/), les définitions des agents dans
[`.claude/agents/`](.claude/agents/).

L'auteur fixe le produit : règles métier, arbitrages de la revue, textes de l'interface, priorités. Les
décisions prises sont consignées dans [`docs/agents/chef.md`](docs/agents/chef.md).

## Feuille de route

Faire de DiagBase un moteur d'extraction de documents normés, l'immobilier restant le domaine phare : une
architecture en **domaines** (contrat, registre, tables par domaine), puis trois domaines vitrines —
**factures fournisseurs**, **contrôles techniques automobiles**, **baux de location**. Conception et plan en
phases : [docs/domaines.md](docs/domaines.md). État détaillé : [docs/ETAT.md](docs/ETAT.md).

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/guide-utilisateur.md) | déposer, relire, interroger, administrer |
| [Guide développeur](docs/guide-developpeur.md) | installer, configurer, tester, étendre |
| [Architecture](docs/architecture.md) | composants, machine à états, boucle d'apprentissage, données |
| [Modèle de données](docs/modele.md) | tables, vues, migrations |
| [Choix techniques](docs/choix-techniques.md) | pourquoi deux compteurs, des alias, du SQL en lecture seule… |
| [Résultats du benchmark](docs/resultats.md) | précision, validation automatique, alias, coût |
| [État du projet](docs/ETAT.md) | ce qui marche, ce qui reste |
| [Spécification](docs/SPEC.md) | référence fonctionnelle |

## Licence

[MIT](LICENSE). Toutes les données sont **100 % synthétiques** (`scripts/generer_demo.py`) : villes, rues,
cabinets, personnes et numéros de certification sont inventés. Contributions : [CONTRIBUTING.md](CONTRIBUTING.md) ;
sécurité : [SECURITY.md](SECURITY.md).
