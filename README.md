# DiagBase

[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab.svg)
![React 19 + TypeScript](https://img.shields.io/badge/React%2019-TypeScript-3178c6.svg)
![Tests](https://img.shields.io/badge/tests-2409%20Python%20%2B%20193%20Vitest-2e7d32.svg)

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

| Accueil des factures (thème clair) | Accueil de l'immobilier (thème sombre) |
|---|---|
| ![Accueil du domaine factures](docs/captures/react/refonte-accueil-factures-bureau-clair.png) | ![Accueil du domaine immobilier en thème sombre](docs/captures/react/refonte-accueil-immobilier-bureau-sombre.png) |

*Chaque domaine a sa couleur, son illustration et son accueil : ce qui attend une décision d'abord.*

**Sommaire** : [Les quatre domaines](#les-quatre-domaines) · [Lancer la démo](#lancer-la-démo) ·
[Parcours d'un document](#parcours-dun-document) · [Fonctionnalités](#ce-que-fait-diagbase) ·
[Avec ou sans base de référence](#avec-ou-sans-base-de-référence) · [Assistant](#assistant--chiffres-et-documents) ·
[Brancher une vraie IA](#brancher-une-vraie-ia) · [Intégrations](#intégrations) · [Configuration](#configuration) ·
[Sécurité](#sécurité) · [Résultats](#résultats-mesurés-immobilier) · [Limites](#limites) ·
[Architecture](#architecture) · [Développer](#développer) · [Documentation](#documentation)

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

![Détail d'une facture : champs lus dans le document](docs/captures/react/domaine-facture-detail-bureau.png)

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
[docs/qa/docker.md](docs/qa/docker.md). La construction de l'image télécharge aussi un petit modèle local pour la
recherche par le sens ; s'il manque, l'application se contente des mots.

Pour repartir de zéro (efface la base et les fichiers de la démo) : `docker compose down -v`.

Sans Docker (SQLite, détails dans le [guide développeur](docs/guide-developpeur.md)) :

```bash
uv venv .venv && uv pip install -e ".[dev]" && . .venv/bin/activate
diagbase init && diagbase demo --domaine tous     # 200 diagnostics + 30 documents par vitrine
(cd web && npm ci && npm run build)
DIAGBASE_EMBEDDED_WORKER=true uvicorn diagbase.main:app   # http://localhost:8000
```

## Parcours d'un document

1. **Dépôt** : le fichier est reconnu (doublon ou non), un dossier de plusieurs diagnostics est découpé.
2. **Lecture** : texte du PDF ou du Word, OCR pour un scan ; le domaine et le type sont détectés.
3. **Extraction** : l'IA remplit le schéma du type ; une valeur absente reste vide. Chaque valeur est retrouvée
   dans la page.
4. **Contrôle** : règles du domaine, comparaison à la base de référence, score sur 100 expliqué.
5. **Versement ou revue** : au-dessus du seuil et sans erreur bloquante, le document entre en base ; sinon une
   personne tranche, et sa décision sert aux documents suivants.
6. **Utilisation** : questions en français, assistant, exports, webhooks, serveur MCP.

## Ce que fait DiagBase

Tout ce qui suit vaut pour les quatre domaines, sauf mention contraire.

- **Dépôt** par l'interface (un ou plusieurs fichiers, ou une archive **.zip**), l'API ou un dossier surveillé
  (`inbox/`, ou `inbox/<domaine>/` pour imposer le domaine) : PDF texte, PDF scannés (page penchée redressée
  avant l'OCR tesseract) et Word (.docx). Le domaine et le type sont détectés ; on peut aussi choisir le domaine
  au dépôt, ce qui limite la détection. Un dossier
  qui regroupe plusieurs diagnostics d'un bien dans un seul PDF est **découpé** au dépôt. Doublons détectés
  par empreinte ; fichiers trop gros (plus de 50 Mo, ou page démesurée) refusés avec un
  message clair.
- **Pipeline à états** : workers en base (`SELECT … FOR UPDATE SKIP LOCKED`), deux compteurs de reprise
  (structure / données), watchdog, journal de chaque transition, bouton « Relancer ».
- **Extraction sans invention** : schéma Pydantic par type de document, `null` si la valeur est absente,
  aucun verdict déduit, extrait justificatif exact. Un verdict illisible n'est jamais deviné : il reste vide et
  le document part en revue avec l'alerte « verdict illisible ».
- **Double lecture, en option** : les champs critiques (verdicts, totaux, loyer, dates) sont lus deux fois ; en
  cas de désaccord, le champ est vidé et les deux lectures sont montrées côte à côte au relecteur, encadrées
  dans la page. Désactivée par défaut.
- **Localisation et confiance par champ** : chaque valeur est retrouvée là où elle est écrite dans la page et
  encadrée en revue ; chaque champ reçoit un niveau (sûre, à vérifier, douteuse) avec sa raison.
- **Moteur qualité** : score pondéré expliqué critère par critère, règles de cohérence du domaine,
  concordance avec une base de référence (diagnostiqueurs, fournisseurs, bailleurs, centres de contrôle),
  erreurs bloquantes, alerte de dérive.
- **Revue qui apprend** : une variante validée devient un **alias** qui corrige les documents suivants
  (« N autres rapports corrigés grâce à votre décision ») ; file triée par impact.
- **Historique des valeurs** : toute valeur modifiée (revue, alias, fusion, nouvelle extraction) laisse une
  ligne ancienne → nouvelle valeur, avec sa source et son auteur ; rien n'est effacé.
- **Questions en français → SQL**, une vue par domaine (`v_diagnostics_complets`, `v_factures`, `v_baux`,
  `v_controles_techniques`) : garde-fou sqlglot (un seul `SELECT`, une seule vue), rôle PostgreSQL en lecture
  seule avec délai maximal, SQL affiché, champs vides signalés, export CSV / Excel, mode expert sans IA.
- **Assistant** qui combine les chiffres de la base et le texte des documents, toujours avec ses sources
  ([détail](#assistant--chiffres-et-documents)).
- **Recherche dans les documents** : par les mots (PostgreSQL avec racines françaises et accents ignorés, SQLite
  FTS5 en dev), complétée en option par le **sens** (vecteurs, pgvector).
- **Exports** CSV et Excel du suivi, de la file de revue et des réponses aux questions.
- **Interface** : une couleur et un accueil par domaine, thème clair ou sombre, utilisable sur téléphone,
  animations coupées si le système le demande.
- **Aide contextuelle « ? »** sur chaque écran (bouton ou touche `?`), et guide utilisateur servi par
  l'application.
- **Administration** : rôles vérifiés côté serveur (un test échoue si une route n'en déclare pas), comptes et
  mots de passe, alias, réglages, sauvegarde / restauration, purge du journal ; fusion annulable des doublons
  de biens et de diagnostiqueurs (immobilier seulement).

| Suivi filtré sur les factures | Assistant : passages cités | Questions en français → SQL |
|---|---|---|
| ![Suivi des factures](docs/captures/react/domaine-suivi-factures-bureau.png) | ![Assistant](docs/captures/react/assistant-documents-bureau.png) | ![Questions](docs/captures/react/questions-reponse-bureau.png) |

## Avec ou sans base de référence

Une base de référence (diagnostiqueurs, fournisseurs, bailleurs, centres de contrôle) permet de vérifier **qui**
a émis le document. DiagBase fonctionne aussi sans elle :

- **Référence chargée** (fichier CSV) : une entité inconnue ou différente bloque le document et l'envoie en revue.
- **Pas de référence** : ce contrôle est retiré du score, sans pénalité, et la fiche affiche « Non vérifié contre
  un registre ». Toutes les autres vérifications (totaux, dates, verdicts, doublons) restent actives.
- **Référence apprise** : quand un relecteur valide un document, ses entités inconnues entrent dans la référence,
  avec la date, le relecteur et le rapport d'origine. Rien n'est appris d'un document validé sans humain ou
  validé de force. L'administrateur peut consulter, corriger, retirer et exporter ces entrées.

Le prix de l'absence de référence est mesuré (`python scripts/benchmark.py --sans-reference`) : plus de documents
passent sans humain (immobilier : 196 sur 200 au lieu de 155), mais les erreurs d'identité ne sont plus repérées
et la base finale est un peu moins exacte.

| Base finale exacte | Avec référence | Sans référence |
|---|---|---|
| Diagnostics immobiliers | 99,9 % | 97,8 % |
| Factures fournisseurs | 100 % | 96,0 % |
| Baux de location | 100 % | 94,5 % |
| Contrôles techniques automobiles | 100 % | 97,9 % |

## Assistant : chiffres et documents

L'assistant choisit le chemin selon la question :

| Question | Chemin |
|---|---|
| « Comment relancer un rapport ? » | **aide** : le guide utilisateur |
| « Combien de DPE classés F ou G ? » | **SQL** : la vue du domaine, en lecture seule, SQL affiché |
| « Selon les rapports, y a-t-il des indices d'infestation de termites ? » | **documents** : passages cités, avec la page |
| « Pour les DPE classés G, que recommandent les rapports ? » | **combiné** : le SQL choisit les documents, la recherche lit leurs passages |

Il ne répond qu'à partir d'une source affichée (ligne du tableau ou passage), sinon il dit qu'il n'a rien trouvé.
Avec une clé d'IA, il rédige une réponse et toute phrase sans citation valide est retirée ; sans clé, il montre le
tableau et les passages. La recherche par le sens complète celle par les mots mais ne répond jamais seule.

![Assistant : réponse combinée, tableau et passages cités](docs/captures/react/assistant-combinee-bureau.png)

## Brancher une vraie IA

Par défaut, l'IA est un **mock** déterministe qui ne connaît que les documents de la démo. Pour lire de vrais
documents, il faut un modèle, appelé par [litellm](https://docs.litellm.ai/) (Anthropic, OpenAI, Mistral, modèle
local…) :

```bash
export ANTHROPIC_API_KEY=...            # jamais dans le dépôt
export DIAGBASE_AI_PROVIDER=litellm
export DIAGBASE_AI_MODEL=anthropic/claude-sonnet-5-5
docker compose up --build
```

**Attention** : sur une base vide, le worker Docker dépose les documents de démonstration ; avec une vraie IA, leur
lecture est facturée. Lancez d'abord la démo en mode mock, puis ajoutez la clé.

Le texte des documents est alors envoyé au fournisseur choisi. `docker-compose.yml` ne transmet que les variables
qu'il cite, dont `ANTHROPIC_API_KEY` : pour un autre fournisseur ou un autre réglage, ajoutez la variable dans ce
fichier.

## Intégrations

- **API JSON** : toute l'interface passe par elle ; schéma interactif sur <http://localhost:8000/docs>.
- **Webhooks signés** : un message part quand un rapport est versé, mis en revue ou en erreur. Signature
  HMAC-SHA256 (`X-DiagBase-Signature`), nouvelles tentatives espacées, journal des envois, adresses internes
  refusées par défaut. [Guide](docs/guide-utilisateur.md#webhooks).
- **Serveur MCP** : un assistant IA (Claude Desktop, Claude Code, tout client MCP) peut interroger la base,
  chercher dans les documents, lire un rapport ou en déposer un, avec un jeton personnel et les droits du compte.
  Avec Docker : adresse `/mcp`. Sans Docker : extra `.[mcp]`, puis `/mcp` ou la commande `diagbase mcp`. [Installation](docs/mcp.md).
- **Dossier surveillé** : tout fichier posé dans `inbox/` est déposé.

## Configuration

Les réglages principaux ; la liste complète est dans le
[guide développeur](docs/guide-developpeur.md#configuration-variables-denvironnement).

| Variable | Défaut | Rôle |
|---|---|---|
| `DIAGBASE_DATABASE_URL` | SQLite dans `./var` | base principale (PostgreSQL 16 en production) |
| `DIAGBASE_READONLY_DATABASE_URL` | vide | connexion en lecture seule des questions, obligatoire en PostgreSQL |
| `DIAGBASE_SECRET_KEY` | vide (clé aléatoire créée au premier démarrage) | signature des sessions |
| `DIAGBASE_ACCES_ANONYME` | `true` | `false` : un compte est obligatoire, même pour consulter |
| `DIAGBASE_AI_PROVIDER` / `DIAGBASE_AI_MODEL` | `mock` / `anthropic/claude-sonnet-5-5` | IA simulée, ou `litellm` et son modèle |
| `DIAGBASE_QUALITY_THRESHOLD` | 60 | score minimal pour verser sans humain (modifiable en administration) |
| `DIAGBASE_DOUBLE_LECTURE` | `false` | lit deux fois les champs critiques |
| `DIAGBASE_LLM_MODEL_SECONDE_LECTURE` | vide | modèle de la seconde lecture (vide : le même) |
| `DIAGBASE_EMBEDDINGS_MODEL` | vide (modèle local avec Docker) | recherche par le sens |
| `DIAGBASE_WEBHOOKS_URL_INTERNES` | `false` | autorise les webhooks vers un réseau privé |
| `DIAGBASE_OCR_ENABLED` / `DIAGBASE_OCR_LANG` | `true` / `fra` | OCR des scans |

## Sécurité

- **Trois rôles**, vérifiés côté serveur : lecteur (consulter, interroger), relecteur (déposer, relire),
  administrateur (comptes, réglages, références, webhooks).
- **Visiteurs** : par défaut, une personne sans compte peut consulter et interroger la base, comme un lecteur.
  `DIAGBASE_ACCES_ANONYME=false` rend le compte obligatoire.
- **Connexion** : cinq échecs imposent une minute d'attente ; changer de mot de passe ferme les autres sessions.
- **SQL généré enfermé** : un seul `SELECT`, une seule vue, fonctions autorisées seulement, rôle PostgreSQL en
  lecture seule, délai et nombre de lignes limités.
- **Fichiers déposés** : taille, nombre de pages et contenu décompressé limités ; archives .zip contrôlées.
- **Docker** : l'application tourne sans privilèges et n'est ouverte qu'à votre ordinateur (`127.0.0.1`).
- **Avant toute mise en ligne** : changez les mots de passe des comptes de démonstration (identiques à
  l'identifiant) et ceux de la base, fermez l'accès sans compte, et placez l'application derrière HTTPS.

Signaler une faille et points contrôlés : [SECURITY.md](SECURITY.md).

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
figées : **onze fichiers courts**, un par partie du cœur (`types`, `schemas`, `extraction`, `controle`,
`versement`, `vue`, `colonnes`, `questions`, `reference`, `benchmark`, `tableau`), plus ses tables (`modeles.py`), son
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
- **Double lecture et recherche par le sens** : leur gain n'est pas encore mesuré avec de vrais modèles ; avec le
  mock, la double lecture n'évite aucune valeur fausse et ajoute 12 documents en revue sur 290.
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

## Développer

```bash
uv venv .venv && uv pip install -e ".[dev,mcp]" && . .venv/bin/activate
ruff check . && ruff format --check . && mypy && pytest && python scripts/check_coverage.py
cd web && npm ci && npm run lint && npm run build && npm test -- --run
```

2 409 tests Python (dont 3 parcours navigateur Playwright ; les tests PostgreSQL sont sautés sans base) et
193 tests Vitest pour l'interface. Aucun appel réseau dans les tests : l'IA y est simulée. Des **empreintes**
(`tests/qualite/empreintes.json`) signalent tout changement involontaire des consignes envoyées à l'IA, des schémas,
de l'API ou des évaluations. La CI GitHub Actions rejoue ces vérifications à chaque pull request.

| Dossier | Contenu |
|---|---|
| `diagbase/domaines/` | un dossier par domaine, et le contrat commun |
| `diagbase/pipeline/`, `extraction/`, `quality/`, `review/` | états et workers, lecture, contrôle, revue |
| `diagbase/nlsql/`, `assistant/`, `mcp/` | questions en SQL, assistant, serveur MCP |
| `diagbase/api/`, `web/` | API JSON, interface React |
| `alembic/`, `docker/`, `scripts/`, `tests/` | migrations, démarrage Docker, démo et benchmark, tests |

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
| [Serveur MCP](docs/mcp.md) | brancher un assistant IA, jetons, outils |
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
