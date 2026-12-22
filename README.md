# DiagBase

[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab.svg)
![React 19 + TypeScript](https://img.shields.io/badge/React%2019-TypeScript-3178c6.svg)
![Tests](https://img.shields.io/badge/tests-2079%20Python%20%2B%20160%20Vitest-2e7d32.svg)

**Moteur d'extraction fiable de documents normés.** Des PDF, des scans ou des fichiers Word deviennent des
données validées : chaque valeur est lue dans le document, encadrée là où elle est écrite et notée d'un niveau
de confiance ; rien n'est inventé ni déduit. Ce qui est douteux part en **revue humaine**, et la revue
**apprend** : une variante validée corrige les documents suivants. Les données s'interrogent par des
**questions en français traduites en SQL en lecture seule**.

Le **diagnostic immobilier** (DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez) est le domaine
phare, le plus complet. Trois domaines vitrines, plus légers, montrent que le moteur ne dépend pas du
domaine : **factures fournisseurs**, **baux de location**, **contrôles techniques automobiles**.

> Répondre en 30 secondes à « ce bien a-t-il déjà été diagnostiqué pour X, avec quel résultat, et est-ce
> encore valide ? » — ou « quelles factures de ce fournisseur ont un total incohérent ? » — sans jamais
> inventer une valeur absente du document.

![Revue d'un rapport : chaque valeur est encadrée dans la page, avec sa confiance](docs/captures/react/zones-revue-bureau.png)

*Écran de revue : la valeur choisie est encadrée dans la page du document ; les champs sont triés du plus
douteux au plus sûr, chacun avec sa raison.*

## Les quatre domaines

Chiffres du benchmark ([détail](docs/resultats.md)), IA en **mode mock déterministe** (sans réseau ni clé),
sur les documents synthétiques du dépôt :
`python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20`.

| Domaine | Types de document | Ce qui est contrôlé (jamais corrigé) | Documents | Champs exacts | Versés sans humain | Interventions économisées par les alias |
|---|---|---|---|---|---|---|
| **Diagnostics immobiliers** | DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez | verdict écrit, cohérence classe / consommation, points de contrôle, validité par la règle du type, base de référence des diagnostiqueurs | 200 | 99,9 % | 155 / 200 (78 %) | 33 |
| **Factures fournisseurs** | facture, avoir | somme des lignes = HT, HT + TVA = TTC, taux de TVA connu, échéance, signe, même numéro avec un autre montant | 30 | 98,7 % | 13 / 30 (43 %) | 5 |
| **Baux de location** | bail vide, bail meublé | dépôt de garantie, durée minimale, forfait de charges, dates, loyer au m² plausible | 30 | 99,8 % | 10 / 30 (33 %) | 9 |
| **Contrôles techniques automobiles** | contrôle périodique, contre-visite | verdict écrit ↔ défaillance la plus grave, kilométrage croissant, agrément, VIN, validité par la règle écrite | 30 | 99,6 % | 18 / 30 (60 %) | 4 |

Les générateurs des vitrines plantent volontairement des écarts (de 20 à 25 % des documents) : un écart écrit dans le
document n'est jamais tranché par la machine, il reste en revue. Après la revue simulée, la base finale est
exacte à 99,9 % (immobilier) et 100 % (vitrines).

| Sélecteur de domaine | Détail d'une facture |
|---|---|
| ![Sélecteur de domaine dans l'en-tête](docs/captures/react/domaine-selecteur-choix-bureau.png) | ![Détail d'une facture : champs lus et lignes](docs/captures/react/domaine-facture-detail-bureau.png) |

*Le sélecteur de l'en-tête (Tous, ou un domaine) est mémorisé et filtre tous les écrans ; le dépôt détecte le
domaine tout seul. Le détail d'un document est construit d'après son schéma et les libellés fournis par
l'API : les vitrines n'ont aucun code propre dans l'interface.*

## Lancer la démo

```bash
git clone https://github.com/Elysios05/diagbase.git && cd diagbase && docker compose up --build
```

Puis ouvrir <http://localhost:8000>. Comptes de démonstration : `lecteur`, `relecteur`, `admin` (mot de passe =
identifiant). Aucune clé d'API n'est nécessaire : l'IA tourne en mode **mock** déterministe. Le worker dépose
200 rapports immobiliers fictifs, 5 dossiers multi-diagnostics et 30 documents par vitrine, puis les traite
sous vos yeux ; la file de revue se remplit en quelques minutes. Pas-à-pas et dépannage :
[docs/qa/docker.md](docs/qa/docker.md).

Sans Docker (SQLite, détails dans le [guide développeur](docs/guide-developpeur.md)) :

```bash
uv venv .venv && uv pip install -e ".[dev]" && . .venv/bin/activate
diagbase init && diagbase demo --domaine tous     # 200 diagnostics + 30 documents par vitrine
(cd web && npm ci && npm run build)
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app   # http://localhost:8000
```

## Ce que fait DiagBase

Tout ce qui suit vaut pour les quatre domaines, sauf mention contraire.

- **Dépôt** par l'interface, l'API ou un dossier surveillé (`inbox/`, ou `inbox/<domaine>/` pour imposer le
  domaine) : PDF texte, PDF scannés (page penchée redressée avant l'OCR tesseract) et Word (.docx). Le domaine
  et le type sont détectés ; on peut aussi choisir le domaine au dépôt, ce qui limite la détection. Un dossier
  qui regroupe plusieurs diagnostics d'un bien dans un seul PDF est **découpé** au dépôt. Doublons détectés
  par empreinte ; fichiers de plus de 50 Mo refusés avec un message clair.
- **Pipeline à états** : workers en base (`SELECT … FOR UPDATE SKIP LOCKED`), deux compteurs de reprise
  (structure / données), watchdog, journal de chaque transition, bouton « Relancer ».
- **Extraction sans invention** : schéma Pydantic par type de document, `null` si la valeur est absente,
  aucun verdict déduit, extrait justificatif exact. Un verdict illisible n'est jamais deviné : il reste vide et
  le document part en revue avec l'alerte « verdict illisible ».
- **Localisation et confiance par champ** : chaque valeur est retrouvée là où elle est écrite dans la page et
  encadrée en revue ; chaque champ reçoit un niveau (sûre, à vérifier, douteuse) avec sa raison.
- **Moteur qualité** : score pondéré expliqué critère par critère, règles de cohérence du domaine,
  concordance avec une base de référence (diagnostiqueurs, fournisseurs, bailleurs, centres de contrôle),
  erreurs bloquantes, alerte de dérive.
- **Revue qui apprend** : une variante validée devient un **alias** qui corrige les documents suivants
  (« N autres rapports corrigés grâce à votre décision ») ; file triée par impact, brouillon conservé.
- **Historique des valeurs** : toute valeur modifiée (revue, alias, fusion, nouvelle extraction) laisse une
  ligne ancienne → nouvelle valeur, avec sa source et son auteur ; rien n'est effacé.
- **Questions en français → SQL**, une vue par domaine (`v_diagnostics_complets`, `v_factures`, `v_baux`,
  `v_controles_techniques`) : garde-fou sqlglot (un seul `SELECT`, une seule vue), rôle PostgreSQL en lecture
  seule avec délai maximal, SQL affiché, champs vides signalés, export CSV / Excel, mode expert sans IA.
- **Assistant** : il aiguille chaque question vers le guide (aide), le texte des documents (passages cités,
  avec lien vers la page) ou le SQL ; il ne répond qu'à partir d'une source affichée, sinon il dit qu'il n'a
  rien trouvé. Avec une clé d'IA, une phrase sans citation valide est retirée de la réponse.
- **Recherche plein texte** dans les documents (PostgreSQL avec racines françaises et accents ignorés,
  SQLite FTS5 en dev).
- **Aide contextuelle « ? »** sur chaque écran (bouton ou touche `?`), et guide utilisateur servi par
  l'application.
- **Administration** : rôles vérifiés côté serveur (un test échoue si une route n'en déclare pas), comptes et
  mots de passe, alias, réglages, sauvegarde / restauration, purge du journal ; fusion annulable des doublons
  de biens et de diagnostiqueurs (immobilier seulement).

| Suivi filtré sur les factures | Assistant : passages cités | Questions en français → SQL |
|---|---|---|
| ![Suivi des factures](docs/captures/react/domaine-suivi-factures-bureau.png) | ![Assistant](docs/captures/react/assistant-documents-bureau.png) | ![Questions](docs/captures/react/questions-reponse-bureau.png) |

## Résultats mesurés (immobilier)

Le domaine phare, sur 200 documents (150 PDF texte, 20 PDF scannés, 30 Word), IA en mode mock déterministe
(même commande que plus haut ; [détail et sections des vitrines](docs/resultats.md)) :

| Mesure | Valeur |
|---|---|
| Sorties d'extraction valides au schéma | 200 / 200 |
| Champs exacts : PDF texte / scannés (OCR) / Word | 100,0 % / 98,8 % / 100,0 % |
| Valeurs localisées dans la page : PDF texte / scannés | 100,0 % / 95,8 % |
| Versés sans intervention humaine | 155 / 200 (78 %) |
| Interventions humaines économisées par les alias | 33 (45 rapports en revue → 12 interventions) |
| Coût IA estimé par rapport, reprises comprises | 1,25 cent de dollar |
| Dossiers multi-diagnostics découpés exactement (type + pages) | 10 / 10 |
| Verdicts faux sur 20 scans abîmés (penchés, bruités, basse résolution) | 0 |

## Ajouter un domaine

Un domaine est un dossier `diagbase/domaines/<code>/` de modules Python ordinaires, décrit par des dataclasses
figées : **dix fichiers courts**, un par partie du cœur (`types`, `schemas`, `extraction`, `controle`,
`versement`, `vue`, `colonnes`, `questions`, `reference`, `benchmark`), plus ses tables (`modeles.py`), son
générateur de démo (`demo/`) et son assemblage (`__init__.py`). S'y ajoutent une migration et une ligne dans
le registre écrit à la main (`diagbase/domaines/__init__.py`). Pas de plugin chargé dynamiquement. Le cœur
(pipeline, OCR, localisation, qualité, revue, questions, API, écrans) lit tout par le registre : l'ajout des
baux n'a changé aucune ligne du cœur. Le corpus de non-confusion et le benchmark couvrent un domaine dès qu'il
est enregistré.

Pas-à-pas avec l'exemple des factures : [docs/domaines.md, « Ajouter un domaine »](docs/domaines.md#6-ajouter-un-domaine).

## Limites

- **Données synthétiques** : les documents sont produits par le générateur du dépôt ; leur mise en page est
  plus régulière que celle de vrais documents, et le lecteur mock connaît le vocabulaire des émetteurs fictifs
  et les deux mises en page de chaque vitrine. Sa précision mesure surtout la chaîne (texte, routage, schéma,
  qualité), pas une IA.
- **Mesure avec une vraie IA non publiée** : le fournisseur litellm est branché et testé avec un appel simulé ;
  `python scripts/benchmark.py --reel` mesurera un vrai modèle quand une clé sera fournie.
- **Scans très bruités** : 46,3 % de champs exacts seulement (immobilier). Aucun verdict faux, mais beaucoup de
  rapports partent en revue.
- **Vitrines volontairement simples** : règles métier simplifiées, sans cas particuliers (un bail étudiant
  de 9 mois part en revue, un humain tranche) ; pas d'écrans de fusion de doublons.
- Le coût est une estimation (prompt réellement construit, prix configurable par million de jetons).

## Architecture

Une application FastAPI sert l'API JSON et l'interface React (`/app/`). Des workers séparés réclament les
documents dans la base (pas de Redis) et les font passer par les états : dépôt → extraction (texte, OCR,
détection du domaine et du type, IA, localisation) → moteur qualité → versement dans les tables du domaine, ou
revue humaine. Chaque domaine a ses tables et sa vue ; les questions ne lisent qu'une vue à la fois, via un
rôle PostgreSQL en lecture seule. Schémas Mermaid : [docs/architecture.md](docs/architecture.md) ; conception
des domaines : [docs/domaines.md](docs/domaines.md).

**Pile technique** : Python 3.12 · FastAPI · SQLAlchemy 2 + Alembic · PostgreSQL 16 (SQLite en dev et
tests) · Pydantic v2 · litellm · pdfplumber, pypdfium2, tesseract, python-docx · sqlglot ·
React 19 + TypeScript (strict) + Vite · pytest, Vitest, Playwright · ruff, mypy, oxlint · Docker Compose ·
GitHub Actions.

**Tests** : 2 079 tests Python (dont 3 parcours navigateur Playwright ; les tests PostgreSQL sont sautés sans
base) et 160 tests Vitest pour l'interface. Aucun appel réseau dans les tests : l'IA y est simulée.

## Construit avec des agents IA

DiagBase a été développé avec **Claude Code**, organisé comme une petite équipe : un chef de projet et sept
équipes (données, extraction, pipeline, contrôle, questions, interface, qualité & CI), chacune propriétaire de
ses fichiers — y compris dans chaque dossier de domaine, où chaque fichier appartient à une équipe. Le travail
passe par des issues GitHub : **une issue, une branche, une pull request**, relue et fusionnée par le chef. Les
règles communes sont dans [`CLAUDE.md`](CLAUDE.md), les briefs et journaux de chaque équipe dans
[`docs/agents/`](docs/agents/), les définitions des agents dans [`.claude/agents/`](.claude/agents/).

L'auteur fixe le produit : règles métier, arbitrages de la revue, textes de l'interface, priorités. Les
décisions prises sont consignées dans [`docs/agents/chef.md`](docs/agents/chef.md) et, pour les domaines, dans
[`docs/domaines.md`](docs/domaines.md) §5.

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/guide-utilisateur.md) | déposer, relire, interroger, administrer |
| [Guide développeur](docs/guide-developpeur.md) | installer, configurer, tester, étendre |
| [Architecture](docs/architecture.md) | composants, registre des domaines, machine à états, boucle d'apprentissage |
| [Domaines](docs/domaines.md) | contrat d'un domaine, les trois vitrines, décisions, ajouter un domaine |
| [Modèle de données](docs/modele.md) | tables, vues, migrations |
| [Choix techniques](docs/choix-techniques.md) | pourquoi deux compteurs, des alias, du SQL en lecture seule… |
| [Résultats du benchmark](docs/resultats.md) | précision, validation automatique, alias, coût, par domaine |
| [État du projet](docs/ETAT.md) | ce qui marche, ce qui reste |
| [Spécification](docs/SPEC.md) | référence fonctionnelle |

## Licence

[MIT](LICENSE). Toutes les données sont **100 % synthétiques** (`scripts/generer_demo.py` et les générateurs
de `diagbase/domaines/<code>/demo/`) : villes, rues, cabinets, fournisseurs, bailleurs, centres de contrôle,
marques, personnes et numéros (certification, identifiants d'entreprise, TVA, VIN, immatriculation) sont
inventés ; ceux des vitrines sont invalides par construction. Contributions : [CONTRIBUTING.md](CONTRIBUTING.md) ;
sécurité : [SECURITY.md](SECURITY.md).
