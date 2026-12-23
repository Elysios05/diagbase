# Architecture en domaines — conception

> Statut : conception validée (11 déc 2026), phases 1 et 2 livrées, phase 3 en cours (22 déc). Décisions
> d'Alexandre en section 5 ; guide « Ajouter un domaine » en section 6.
> Décision d'Alexandre du 11 déc : DiagBase devient un **moteur d'extraction fiable de documents normés** (rien
> d'inventé, chaque valeur a sa zone dans la page, confiance par champ, revue qui apprend par alias, questions en
> français traduites en SQL en lecture seule). L'immobilier reste le domaine phare, complet. Trois domaines
> vitrines plus légers s'y ajoutent, démontrables **sans clé d'API** (mode mock) : **factures fournisseurs**,
> **contrôles techniques automobiles**, **baux de location**. Toutes les données restent synthétiques. Aucun
> domaine industriel ou chimique.

## 0. Principes

- **Ce qui fait la valeur du projet ne dépend pas du domaine** : machine à états, reprises, OCR, découpage des
  liasses, localisation des valeurs, score pondéré, revue qui apprend, garde-fou SQL. Un domaine n'apporte que des
  **données** (types, champs, libellés, motifs) et quelques **fonctions courtes** (règles de cohérence, versement,
  lecteur mock).
- **Le plus simple possible** : un domaine est un dossier de modules Python ordinaires, décrit par des dataclasses
  figées ; le registre est un dictionnaire écrit à la main. Pas de plugin chargé dynamiquement, pas de point
  d'entrée, pas de métaclasse, pas de décorateur d'enregistrement.
- **Un fichier, une équipe** : dans chaque dossier de domaine, chaque fichier appartient à l'équipe qui possède la
  partie correspondante du cœur.
- **Phase 1 sans aucun changement de comportement**, vérifié mécaniquement (empreintes, benchmark, e2e).

## 1. Inventaire du couplage à l'immobilier

Mesure par recherche (`TypeDiagnostic`, `bien`, `diagnostiqueur`, codes de types, `points_controle`…) puis lecture.
« Immo » = lignes propres à l'immobilier, ordres de grandeur.

### 1.1 Contrats et extraction

| Module (lignes) | Générique | Immo |
|---|---|---|
| `referentiel.py` (205) | archétypes, règle de validité, ajout de mois, structure d'une définition de type (~75) | 8 types, champs communs obligatoires, 8 définitions, seuils DPE et plomb (~130) ; importé par 22 fichiers dont 9 de tests |
| `extraction/schemas.py` (278) | vocabulaire, `AUTRE: …`, base stricte, nombres et dates à la française, `Mesure`, JSON tolérant, routage (~120) | vocabulaires, blocs `Bien` et `Diagnostiqueur`, 8 résultats et schémas (~160) ; clé de type `type_diagnostic` |
| `extraction/prompts.py` (85) | règles absolues 1, 3, 4, 5, 7 et assemblage (~40) | phrase d'introduction, exemples des règles 2 et 6, 8 consignes (~45) |
| `extraction/detection.py` (72) | scores, titres (poids ≥ 10), seuil (~35) | 16 motifs, 3 exclusions (~25) |
| `extraction/heuristique.py` (1 360, lecteur mock) | accents, nettoyage OCR, mesures, dates, vue « libellé : valeur », lignes codées, verdicts illisibles (~330) | `LABELS` (33 champs), vocabulaires écrits, gabarit narratif, lecteurs par type (~1 030) ; lecteurs de lignes codées réutilisables pour les défaillances d'un contrôle technique |
| `extraction/localisation.py` (519) | placement, tolérances, contexte (~420) | clés de listes, champ → libellé, formes écrites, phrases (~80) |
| `extraction/verdicts.py` (203) | audit des verdicts faux | listes de verdicts (~20) |
| `decoupage.py`, `service.py`, `providers.py` | tout | typage par l'énumération, textes d'alerte (~15) |
| `pdftext`, `wordtext`, `mesure_*`, `lecture_docling` | tout | — |

### 1.2 Contrôle, revue, normalisation

| Module (lignes) | Générique | Immo |
|---|---|---|
| `quality/engine.py` (661) | poids, critères, désaccords, alias, champs obligatoires, pénalités, score, historique (~300) | blocages, cohérences DPE/plomb/amiante/composite/Carrez/ERP, mesures, tables de référence, comparaisons, plages de plausibilité (~360) |
| `quality/aliases.py` (119) | index et application | 7 champs d'alias (~10) |
| `quality/libelles.py` (97) | mécanisme, libellés communs | libellés des champs (~60) |
| `quality/verdicts.py` (99) | verdicts illisibles → erreur bloquante | clés de listes (1 ligne) |
| `quality/confiance.py`, `derive.py`, `explication.py` | tout | — |
| `review/service.py` (838) | verrou, décisions, propagation, rejeu, tri, validation forcée (~800) | champs revus, numériques, cas particuliers (~35) |
| `review/garde_alias.py` (50) | — | règle des parcelles cadastrales |
| `normalisation.py` (119) | accents, clé, similarité, adresse | standardisation ville et cadastre, lot, identité d'un bien (~25) |
| `unites.py` (65) | conversion | 4 grandeurs (~15) |

### 1.3 Données, pipeline, questions, interface

| Module (lignes) | Générique | Immo |
|---|---|---|
| `models.py` (444) | `Statut`, `Role`, `Liasse`, `Rapport`, `Alias`, `Journal`, `ScoreHistorique`, `DecisionRevue`, `Utilisateur`, `RequeteJournal`, `RetourRequete`, `AliasDictionnaire`, `Parametre`, `Fusion` | `TypeDiagnosticRow`, `Bien`, `Diagnostiqueur`, `Diagnostic`, `PointControle`, `Mesure`, `RefBien`, `RefDiagnostiqueur` (~190) |
| `views.py` (188) | rôle en lecture seule (une seule vue) | vue, 36 colonnes, SQL v1–v3 ; **importé par les migrations 0001, 0002, 0004, 0008 : figé** |
| `pipeline/versement.py` (286) | — | tout (~270) |
| `pipeline/reclassement.py` | tout | validation par l'énumération |
| `bootstrap.py` (126) | — | types, CSV de référence (~60) |
| `nlsql/translator.py` (672) | aiguillage, analyse, villes, validité, forme, assemblage, appel réel (~420) | motifs, types de bien, classes, colonnes par type, intro (~250) |
| `nlsql/guard.py` et autres | tout | une seule table autorisée (la vue) |
| `nlsql/dictionary.py`, `expert.py`, `suggestions.py`, `variantes.py` | mécanismes | colonnes, exemples, variantes (~75) |
| `api/colonnes.py` (71) | repli | 36 libellés |
| `api/rapports.py` (688) | dépôt, liste, détail, actions | identité du bien, liste des types (~90) |
| `api/diagnostiqueurs.py`, `fusions.py`, `doublons_diagnostiqueurs.py` | — | tout (administration immobilière) |
| `api/exploitation.py`, `ops.py` | utilisateurs, réglages, sauvegarde, tableau de bord, auto-test | doublons de biens, standardisation, comptes par type (~320) |
| `web/src` (15 039 lignes TS) | écrans | libellés de types, bloc « Le bien », doublons et fusions (~300) |

### 1.4 Démo et benchmark

| Module (lignes) | Générique | Immo |
|---|---|---|
| `demo/generator.py` (1 134) | orchestration, Word, doublons, statistiques (~230) | référentiel fictif, cabinets, villes, résultats, erreurs volontaires, vérité (~900) |
| `demo/layouts.py` (804) | aides PDF (~140) | 4 mises en page (~660) |
| `demo/liasses.py`, `scan.py`, `docx_render.py` | assemblage, scan, Word | plan des liasses (~50) |
| `demo_seed.py` (159) | — | tout |
| `benchmark.py` (885) | mesure, revue simulée, Markdown, liasses, scans abîmés (~780) | clés de listes, grandeurs, contrôles de la vue (~100) |

### 1.5 Bilan

- **Environ 5 900 lignes sur 21 100 (28 %) sont propres à l'immobilier** ; ~750 restent des fonctions
  d'administration immobilières (fusions, doublons) qui ne bougent pas.
- **Duplication à supprimer** : la table « liste → clé d'appariement (→ verdict) » existe en 5 exemplaires
  (`heuristique`, `localisation`, `extraction/verdicts`, `quality/verdicts`, `benchmark`) ; le contrat la déclare
  une fois.
- **Contraintes** : les migrations importent `diagbase.views` (figé) ; des tests importent des fonctions internes
  du lecteur mock ; le prompt sert à estimer les jetons du mock (un octet changé fait bouger le coût du benchmark).

## 2. Le contrat d'un domaine

### 2.1 Arborescence et propriétaires

```
diagbase/domaines/
    __init__.py         # Chef        registry: DOMAINES, get_domain(), domain_of_type(), all_types()
    contrat.py          # Chef        Domain, DocumentType, ListSpec, ViewSpec, ReferenceSpec
    immobilier/
        __init__.py     # Chef        DOMAIN = Domain(...): assembly only, no logic
        types.py        # Données     document types, lists, scalar verdicts, validity rules
        schemas.py      # Extraction  Pydantic output models per type
        extraction.py   # Extraction  prompt wording, detection rules, mock reader, reading labels
        controle.py     # Contrôle    blockers, consistency, plausibility, reference, alias/review fields, labels, units
        versement.py    # Pipeline    writes one extraction into the domain tables
        vue.py          # Données     SQL view (versioned) + column descriptions for the AI
        colonnes.py     # Interface   French headings of the view columns
        tableau.py      # Interface   figure of the domain on the home page (#231)
        questions.py    # Questions   mock translator rules, examples, dictionary and expert columns
        reference.py    # Données     loads the reference CSV files
        demo/           # Données     synthetic generator, layouts, ground truth
        benchmark.py    # Qualité     checks of the committed rows
    factures/           # same files + modeles.py (Données: the domain's ORM tables)
    controle_technique/
    baux/
```

Ce qu'un domaine attend de chaque équipe est décrit **dans le dossier de cette équipe** :

```
diagbase/extraction/domaine.py   -> ExtractionSpec
diagbase/quality/domaine.py      -> QualitySpec, plus Check / Critere / CheckContext (leaf module)
diagbase/pipeline/domaine.py     -> CommitSpec
diagbase/nlsql/domaine.py        -> QuestionSpec
diagbase/demo/domaine.py         -> DemoSpec
diagbase/benchmark_domaine.py    -> BenchmarkSpec (Qualité)
```

**Règle d'import (testée)** : un module de domaine n'importe que des modules qui n'importent rien du projet
(`*/domaine.py`, briques de schéma, `normalisation`, `unites`, `models`, `db`), jamais un service. Les classes
`Check`, `Critere`, `Desaccord` sortent d'`engine.py` vers `quality/domaine.py` ; les briques de schéma (`Strict`,
`vocabulary`, `Nombre`, `DateFr`, `Mesure`) vont dans `extraction/champs.py`.

### 2.2 Ce que fournit un domaine

```python
# diagbase/domaines/contrat.py
@dataclass(frozen=True)
class ListSpec:
    key: str  # pairing key of a row: "code", "materiau"
    verdict: str | None  # verdict field of a row: "resultat", "exposition"; None if none


@dataclass(frozen=True)
class DocumentType:
    code: str  # unique across all domains: "DPE", "FACTURE", "CT_PERIODIQUE"
    libelle: str  # "Diagnostic de performance énergétique"
    libelle_court: str  # badges and filters: "DPE", "Amiante"
    archetype: Archetype  # binaire | valeur | composite
    schema: type[BaseModel]  # AI output model for this type
    champs_obligatoires: tuple[str, ...]
    champ_date: str  # date that anchors the document: "date_visite", "date_facture"
    unite_canonique: str | None = None
    validite: ValidityRule | None = None


@dataclass(frozen=True)
class ViewSpec:
    name: str  # "v_diagnostics_complets", "v_factures"
    columns: dict[str, str]  # column -> French description given to the AI
    sql: Callable[[str, int], str]  # (dialect, version) -> CREATE VIEW ...; versions are frozen
    version: int


@dataclass(frozen=True)
class ReferenceSpec:
    load: Callable[[Session, Path], dict[str, int]]  # CSV directory -> rows loaded per table
    is_loaded: Callable[
        [Session], bool
    ]  # rows loaded from the CSV files (learnt rows do not count, #219)


@dataclass(frozen=True)
class Domain:
    code: str  # "immobilier"
    libelle: str  # "Diagnostics immobiliers"
    types: tuple[DocumentType, ...]
    lists: dict[str, ListSpec]  # declared once, used by reader, localisation, quality, benchmark
    verdicts: tuple[str, ...]  # scalar verdict paths under "resultat"
    extraction: ExtractionSpec
    quality: QualitySpec
    commit: CommitSpec
    view: ViewSpec
    column_labels: dict[str, str]  # Interface: French headings of the view columns
    questions: QuestionSpec
    reference: ReferenceSpec
    demo: DemoSpec
    benchmark: BenchmarkSpec
```

```python
# diagbase/extraction/domaine.py  (Extraction)
@dataclass(frozen=True)
class DetectionRule:
    pattern: str  # regex on folded text (no accents, lower case)
    type_code: str
    weight: int  # >= 10: a report title


@dataclass(frozen=True)
class ExtractionSpec:
    intro: str  # first line of the system prompt
    deduction_examples: str  # examples quoted in absolute rule 2
    verdict_examples: str  # examples quoted in absolute rule 6
    instructions: dict[str, str]  # type code -> per-type instruction
    rules: tuple[DetectionRule, ...]
    excluded: tuple[str, ...]  # phrases removed before detection
    read_mock: Callable[[str, str, bool], dict[str, Any]]  # (text, type code, ocr) -> payload
    reading_labels: dict[str, list[str]]  # mock reader labels, reused by localisation
    field_labels: dict[str, str]  # output field -> key of reading_labels
    written_forms: dict[str, list[str]]  # controlled value -> how documents write it
    audited_levels: tuple[str, ...]  # scalar levels audited like verdicts, without a vocabulary
    # Optional, empty by default (#172): a domain whose documents need them fills them.
    compact_labels: frozenset[str]  # labels that only count before a colon (« Surf. »)
    wrap_continuations: tuple[str, ...]  # mock reader: line starts always glued to a bullet
    wrap_stops: tuple[str, ...]  # mock reader: line starts never glued (page footer)
    extra_labels: dict[str, list[str]]  # localisation: labels of narrative reports
    verdict_phrases: dict[tuple[str, str], list[str]]  # (field, value) -> source sentences
    self_evident: frozenset[str]  # written forms enough on their own, found once
    vocabulary_fields: frozenset[str]  # fields whose value is a controlled vocabulary
    negatable_values: frozenset[str]  # values never matched after « non » / « pas »
    glued_fields: dict[str, str]  # verdict audit: list -> field the OCR may glue to the row key
    critical_fields: tuple[str, ...]  # double reading (#217): paths, or lists of Domain.lists
```

**Champs critiques et double lecture (#217).** `critical_fields` (facultatif, vide par défaut) nomme les champs
qu'une seconde lecture indépendante confirme quand `DIAGBASE_DOUBLE_LECTURE=true` : un chemin pointé
(`resultat.classe_energie`, `total_ttc`) ou le chemin d'une liste de `Domain.lists` (`resultat.defaillances` :
le verdict de chaque ligne, appariée par sa clé ; une liste sans verdict n'est pas relue). Un chemin absent du
schéma d'un type est ignoré pour ce type. Déclarés : immobilier — verdicts et classes (`classe_energie`,
`classe_ges`, `presence_*`, `points_controle`, `materiaux`, `risques`) ; factures — `total_ht`, `total_tva`,
`total_ttc`, `date_echeance` ; contrôles techniques — `resultat.verdict`, `resultat.defaillances` ; baux —
`loyer_hc`, `depot_garantie`, `duree`. Accord (comparaison normalisée) : rien ne change. Désaccord : le champ est
vidé (jamais de choix entre les deux lectures) et l'alerte `lectures en désaccord : <champ> (1re lecture « … »,
2de lecture « … »)` le bloque en revue comme un verdict illisible ; l'emplacement de chaque lecture est dans
`Rapport.positions` sous `<champ>#1` et `<champ>#2`. Code : `diagbase/extraction/double_lecture.py`.

```python
# diagbase/quality/domaine.py  (Contrôle)
@dataclass(frozen=True)
class QualitySpec:
    alias_fields: tuple[str, ...]  # identity fields: disagreement = human arbitration
    review_fields: tuple[str, ...]
    numeric_fields: dict[str, type]
    manual_entries: dict[str, Callable[[Any], Any]]  # field -> parser of a hand-typed value
    field_labels: dict[str, str]  # "bien.ville" -> "ville du bien"
    units: dict[str, tuple[str, dict[str, float]]]  # kind -> (canonical unit, factors)
    standardisations: dict[str, Callable[[str], str]]
    alias_guards: dict[str, Callable[[str, str], str | None]]  # may raise AliasAConfirmer
    blockers: Callable[[BaseModel], list[str]]
    measures: Callable[[BaseModel], list[tuple[str, Mesure | None, str]]]
    consistency: Callable[
        [BaseModel, Critere, list[str], date], None
    ]  # date = today (visit in the future)
    reference: Callable[
        [CheckContext, Critere, BaseModel, list[str]], None
    ]  # empty registry: ctx.non_verifie(entity), never blocking (#219)
    registres: tuple[RegistreSpec, ...] = ()  # learnt in review, listed by the admin screen (#219)
    plausibility: Callable[[BaseModel, date], list[tuple[str, str, float | None, float, float]]]
```

```python
# diagbase/pipeline/domaine.py  (Pipeline)
@dataclass(frozen=True)
class CommitSpec:
    # Writes one validated extraction into the domain tables, applying the identity key
    # (re-filing updates, never duplicates) and computing validity. The caller commits.
    # Returns the journal line of the COMMITTED transition ("diagnostic n° 12 versé", P1-5).
    commit: Callable[[Session, Rapport, BaseModel], str]
```

```python
# diagbase/nlsql/domaine.py  (Questions)
@dataclass(frozen=True)
class QuestionSpec:
    subject: str  # "des diagnostics immobiliers" (AI prompt)
    examples: tuple[str, ...]  # suggestions; "{ville}" filled from real values
    dictionary_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    expert_columns: tuple[str, ...]
    detectors: tuple[Callable[[Analysis, dict[str, Any]], None], ...]  # mock understanding
    columns_for: Callable[[list[str]], list[str]]  # columns shown per type
    variant_columns: tuple[str, ...]  # columns whose written variants are suggested
```

`DemoSpec` (Données) : `generate(out_dir, n, seed, **options)` écrit les documents, `verite.json` (valeurs
**écrites** et **canoniques**) et les CSV de référence avec leurs fautes volontaires. `BenchmarkSpec` (Qualité) :
`field_kinds` et `check_committed(session, by_file)`. Le benchmark apparie les lignes d'une liste par la clé
déclarée dans `Domain.lists` (`ListSpec.key`) du domaine du type attendu, lue au moment de la comparaison : une
vitrine n'a rien à ajouter au `BenchmarkSpec` pour ses listes (#192, mandat du chef). Champs facultatifs (#206, mandat du chef) :
`values_match` (comparaison du relecteur simulé, à la tolérance du domaine ; défaut : texte normalisé, nombres
exacts), `manual_fields` (champs obligatoires que le relecteur simulé lit sur le document et saisit quand une
erreur bloquante les nomme ; immobilier : lot, n° de certification, année de construction ; vitrines : aucun) et
`report` (`ReportTexts` : mots du rapport `docs/resultats.md`, type de document, appariement des listes, raisons
de la revue, vérité canonique, tolérance, limites ; défauts génériques). Le relecteur simulé ne tranche jamais
un écart écrit dans le document : le rapport reste en revue, compté dans la synthèse.

Décisions de forme (chef) :
- la clé JSON **`type_diagnostic`** reste pour tous les domaines (stockée dans `json_extrait` et les sorties
  brutes ; la renommer imposerait une migration de données) ; elle est documentée comme « code du type de
  document » ;
- la table `types_diagnostic` garde son nom ;
- la base de schéma de l'immobilier reste telle quelle ; les vitrines partagent une petite base
  `CommonExtraction` (synthèse, confiance, extrait justificatif, alertes) ; un test vérifie que tout schéma expose
  ces 4 champs et la clé de type.

### 2.3 Le registre et son usage par le cœur

```python
# diagbase/domaines/__init__.py
from diagbase.domaines import immobilier

DOMAINES: dict[str, Domain] = {d.code: d for d in (immobilier.DOMAIN,)}


def get_domain(code: str) -> Domain:
    return DOMAINES[code]


def all_types() -> dict[str, DocumentType]:
    return {t.code: t for d in DOMAINES.values() for t in d.types}


def domain_of_type(type_code: str) -> Domain:
    return next(d for d in DOMAINES.values() if any(t.code == type_code for t in d.types))
```

| Cœur | Usage du registre |
|---|---|
| détection, découpage | motifs de tous les domaines (ou du seul domaine choisi au dépôt) |
| prompts, fournisseurs | `intro`, exemples, consigne du type, schéma JSON du type |
| `parse_extraction` | `all_types()[code].schema` |
| lecteur mock | `domain.extraction.read_mock` |
| localisation, audit des verdicts | `domain.lists`, `domain.verdicts`, `reading_labels`, `written_forms` |
| moteur qualité | parties génériques, puis fonctions du domaine, **dans l'ordre actuel des vérifications** |
| alias, revue, standardisation, unités | champs, gardes et unités du domaine (un test refuse un conflit d'unités) |
| versement | `domain_of_type(code).commit.commit(...)` |
| questions | vue du domaine, garde-fou paramétré par cette vue, règles mock, exemples |
| API, auto-test, bootstrap, CLI `demo`, benchmark | parcours de `DOMAINES` |

Tests du contrat (`tests/chef/`) : codes de type uniques ; chaque type a un schéma, une consigne et un motif de
titre ; tout chemin cité a un libellé ; toute colonne de vue a une description et un libellé ; champs d'alias sans
chevauchement entre domaines ; règle d'import respectée.

### 2.4 Modèle de données

**Tables du cœur, déjà génériques** : `rapports`, `liasses`, `journal`, `alias`, `decisions_revue`,
`brouillons_revue`, `scores_historique`, `requetes`, `retours_requetes`, `dictionnaire_alias`, `parametres`,
`utilisateurs` (et les tables à venir `passages`, `historique_valeurs`). **Tables de l'immobilier inchangées** :
`biens`, `diagnostiqueurs`, `diagnostics`, `points_controle`, `mesures`, `ref_biens`, `ref_diagnostiqueurs`,
`types_diagnostic`.

| | A. Tables génériques partagées | B. Tables par domaine (retenue) |
|---|---|---|
| Forme | `documents`, `emetteurs`, `ref_emetteurs` avec attributs JSON ; `diagnostiqueurs` y migre | par vitrine : entité émettrice, référence, document, lignes, une vue |
| Phase 1 | migrer `diagnostiqueurs` change les clés étrangères | rien à toucher |
| SQL et questions | JSON peu lisible pour l'IA, non portable SQLite/PostgreSQL | colonnes typées, vues simples |
| SQLAlchemy | modèle abstrait, attributs dynamiques | modèles ordinaires, `Mapped[...]` |
| Travail parallèle | table partagée = conflits | une migration et des fichiers par domaine |
| Comparaison à la référence | une fonction | une aide commune `check_issuer(ctx, crit, ex, ref_row, fields)` |

**Décision du chef : B.**

Migrations (réversibles, `batch_alter_table` comme dans 0008). Les numéros sont **attribués au moment de lancer
chaque issue** (des migrations 0009+ peuvent arriver d'ici là avec #130, #131, #132) et enchaînés pour éviter deux
têtes Alembic :
- **socle (phase 2)** : `rapports.domaine` (`String(32)`, nullable, indexée ; remplie au dépôt si le domaine est
  choisi, sinon à l'extraction ; lignes existantes → `immobilier`) et `types_diagnostic.domaine` (non nulle,
  défaut `immobilier`) ; sous SQLite, supprimer puis recréer la vue et le rôle (modèle 0008) ;
- **une migration par vitrine** : tables, vue (version 1), droit de lecture ;
- **phase 3** : `requetes.domaine` (nullable).

Règles : une migration fusionnée ne change jamais ; le SQL d'une vue est versionné dans le `vue.py` du domaine ;
une migration qui reconstruit `rapports` sous SQLite recrée **toutes** les vues existantes à sa révision ;
`create_readonly_role(conn, password, timeout, views)` donne la lecture sur chaque vue ; le garde-fou n'autorise
qu'**une** vue par question ; `diagbase/views.py` reste en place (versions 1 à 3 de la vue immobilier).

## 3. Plan en phases

### 3.1 Phase 1 « rangement » : l'immobilier derrière le contrat, aucun changement

**Terminé quand** : empreintes de P1-0 inchangées ; tous les tests passent sans qu'aucune assertion ne change ;
`python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` donne un `docs/resultats.md`
identique (hors ligne « Généré le … ») ; e2e, `ruff`, `mypy`, couverture verts.

**Méthode** : code déplacé tel quel ; jusqu'à P1-10 l'ancien module ré-exportait les noms déplacés ; briques
génériques dans des modules sans import du projet.

| Issue | Équipe | Contenu | Dépend de | Taille |
|---|---|---|---|---|
| **P1-0** | Qualité | `tests/qualite/test_non_regression.py` : empreintes SHA-256 des messages pour les 8 types, des schémas JSON, des sorties mock et des évaluations (graine 42, 40 documents dont scans et Word), du SQL de la vue (2 dialectes), des colonnes et libellés, du schéma OpenAPI, de la traduction mock d'environ 40 questions ; script de comparaison du benchmark | — | S |
| **P1-1** | Chef | `domaines/contrat.py` et `__init__.py` ; `immobilier/__init__.py` ; squelettes des fichiers d'équipe qui ré-exportent le code existant ; tests du contrat ; propriétaires dans `CLAUDE.md` ; contrats partagés étendus | — (après P1-0) | M |
| **P1-2** | Données | `immobilier/types.py` ; `referentiel.py` réduit au générique ; `immobilier/reference.py` ; `bootstrap.py` par le registre (mandat du chef) | P1-1 | M |
| **P1-3a** | Extraction | `extraction/champs.py` ; `immobilier/schemas.py` ; `parse_extraction` et `json_schema_for` par le registre ; `prompts.py` à **octets identiques** ; motifs vers `immobilier/extraction.py` ; codes en `str` | P1-2 | M |
| **P1-6a** | Données | `immobilier/vue.py` au-dessus de `views.py` figé ; `create_readonly_role` reçoit la liste des vues | P1-2 | S |
| **P1-3b** | Extraction | lecteur mock coupé : `extraction/lecture_mock.py` (générique) et lecteurs immobilier ; `localisation` et `extraction/verdicts` lisent le domaine ; `heuristique.py` ré-exporte | P1-3a | L |
| **P1-4a** | Contrôle | `quality/domaine.py` ; `engine.py` générique qui appelle le domaine **dans le même ordre** ; contrôles vers `immobilier/controle.py` | P1-3a | L |
| **P1-5** | Pipeline | `pipeline/domaine.py` ; `immobilier/versement.py` ; aiguillage par le registre ; reclassement | P1-3a | M |
| **P1-6b** | Données | démo vers `immobilier/demo/` ; `diagbase/demo/` garde le générique et `DemoSpec` ; `cli`, `demo_seed`, `scripts/generer_demo.py` par le registre | P1-6a | L |
| **P1-7** | Questions | `nlsql/domaine.py` ; traducteur coupé en moteur et règles immobilier ; dictionnaire, colonnes, suggestions, variantes par le domaine ; `check_sql(..., view=...)` | P1-6a | M |
| **P1-4b** | Contrôle | revue, `garde_alias` → `alias_guards`, standardisations et unités du domaine | P1-4a | M |
| **P1-8** | Interface | `immobilier/colonnes.py` ; colonnes, types, schéma des questions et auto-test par le registre ; **OpenAPI et `web/` inchangés** | P1-6a, P1-7 | S |
| **P1-9** | Qualité | `benchmark_domaine.py`, `immobilier/benchmark.py` ; benchmark et e2e identiques | P1-3b, P1-5, P1-6b | S |
| **P1-10** | Chef | déplacement des définitions de types (énumération, `TYPES`, seuils) de `referentiel.py` vers `immobilier/types.py`, reporté de P1-2 à cause d'un cycle d'import tant que les enveloppes existent (décision du chef, 17 déc), et de même les modèles Pydantic immobiliers de `extraction/schemas.py` vers `immobilier/schemas.py` (#167, décision du chef, 18 déc) ; retrait des ré-exports ; imports des tests (assertions intactes) ; docs ; vérification complète | toutes | M |

**Vagues** : 1) P1-0 ‖ P1-1 ; 2) P1-2 ; 3) P1-3a ‖ P1-6a ; 4) P1-3b ‖ P1-4a ‖ P1-5 ‖ P1-6b ‖ P1-7 ;
5) P1-4b ‖ P1-8 ‖ P1-9 ; 6) P1-10. La phase 1 démarre quand les chantiers en cours au 11 déc (#129, #130, #133,
#135) sont fusionnés, pour éviter les conflits.

**Bilan (P1-10, 19 déc)** : phase 1 terminée. Les définitions des types (`TypeDiagnostic`, `TYPES`, seuils) sont
dans `immobilier/types.py`, les modèles Pydantic dans `immobilier/schemas.py`, `ALIAS_FIELDS` et
`LIBELLES_CHAMPS` dans `immobilier/controle.py` (le cœur les lit par le registre : `quality.aliases.all_alias_fields()`,
`quality.libelles.field_labels()`). Plus aucun ré-export ni `__getattr__` de compatibilité : `referentiel.py` ne
garde que `Archetype`, `ValidityRule`, `add_months` ; `extraction/schemas.py` que `parse_extraction` et
`json_schema_for` ; les modules `extraction/heuristique.py`, `pipeline/versement.py`, `demo/generator.py`,
`demo/layouts.py` et `demo/liasses.py` sont supprimés. Les tests importent depuis les nouveaux modules ; ceux qui
ne vérifiaient que la compatibilité sont retirés. Aucun cycle d'import n'a dû être contourné.

Couplages du cœur à l'immobilier qui restent, à traiter en phase 2 (aucun n'est une enveloppe de compatibilité) :
- l'énumération `TypeDiagnostic` : l'extraction travaille en codes `str` ; seule `detection.type_member` la rend,
  aux bords où les tests et le pipeline comparent des membres ou lisent `.value` (`detect_type` / `type_scores` /
  `title_types`, `decoupage.Segment.type`, le type passé au fournisseur par `extraction/service.py`) (#172) ;
  un type d'un autre domaine passe son code au fournisseur (#190) ; le type de retour de `parse_extraction` et de `evaluate` est `ExtractionBase` (annotation seulement) ;
- ~~`pdftext.reading_score` et la double lecture OCR mesurent une page avec le `Document` immobilier~~ : ils
  utilisent `lecture_mock.reading_document`, aux conventions de tous les domaines (#172) ; `demo/docx_render.py`
  ~~reconnaît encore les libellés immobiliers (`LABELS`)~~ : lit les libellés de tous les domaines par le
  registre, au moment du rendu (#186, fait avec #190) ;
- ~~tables de localisation, cas `materiaux` de l'audit, « Observation : » / « Document fictif » du lecteur~~ :
  champs facultatifs d'`ExtractionSpec` remplis par l'immobilier (#172) ; `clean_ocr` corrige encore « CI. » en
  « Cl. » (correction OCR, sans effet sur un autre domaine) ;
- `nlsql` (`translator`, `dictionary`, `expert`, `suggestions`, `variantes`, `retours`) prend par défaut les
  règles, colonnes et la vue immobilières (`questions=`, `view=`), comme prévu en P3-2 ;
- `benchmark.py` et les mesures d'extraction (`mesure_lecture`, `mesure_reelle`, `extraction/verdicts.audit_directory`)
  appellent directement le générateur immobilier ;
- une copie de `Domain.lists` reste écrite dans le cœur, testée égale au domaine
  (`tests/chef/test_domaines.py`) : `quality.verdicts.CLES_LISTES` (~~`benchmark.LIST_KEYS`~~ : le benchmark lit
  `Domain.lists` par le registre, #192) ; les libellés des
  verdicts de listes (`quality.libelles.LIBELLES_VERDICTS_LISTES`) sont encore dans le cœur.

### 3.2 Phase 2 : les trois domaines vitrines

**Socle** : P2-0a Données (migration socle, rôle multi-vues, `CommonExtraction`, lecteur de lignes codées remonté
dans le générique) ; P2-0b Pipeline (domaine facultatif au dépôt, dossier `inbox/<domaine>/`, détection limitée,
`rapports.domaine` rempli) ; P2-0c Qualité (`benchmark --domaine`, corpus de non-confusion) ; Chef
(`diagbase demo --domaine`).

**Une issue par domaine** (Données : `types`, `modeles`, migration, `vue`, `reference`, `demo/` avec 2 mises en
page, Word et scans ; Extraction : `schemas`, `extraction` ; Contrôle : `controle` ; Pipeline : `versement` ;
Questions : `questions` ; Interface : `colonnes` ; Qualité : `benchmark`), tests dans `tests/domaines/<code>/`.

#### P2-1 Factures fournisseurs (`factures`)

- **Types** : `FACTURE` (total TTC, lignes), `AVOIR` (montants négatifs, facture d'origine).
- **Champs** :
  ```
  fournisseur: raison_sociale, identifiant, tva_intracom, adresse, code_postal, ville
  client: raison_sociale, adresse
  numero, date_facture, date_echeance, devise, facture_origine
  lignes[]: designation, quantite, prix_unitaire (Mesure), taux_tva, montant_ht (Mesure)
  total_ht, total_tva, total_ttc (Mesure: "€", "EUR", "k€")
  ```
- **Contrôle** : somme des lignes = HT, HT + TVA = TTC (**vérifiés, jamais recalculés**) ; taux de TVA connu ;
  échéance ≥ date ; même numéro chez le même fournisseur avec un autre montant → bloquant.
- **Référence** : `ref_fournisseurs`, concordance de la raison sociale avec **alias** (« Papeterie Ventelune »,
  « VENTELUNE PAPETERIE SARL », « Pap. Ventelune ») : cœur de la démonstration. Clé d'identité (fournisseur,
  numéro).
- **Tables** : `fournisseurs`, `ref_fournisseurs`, `factures`, `lignes_facture` ; vue `v_factures`.
- **Taille** : ~1 000 lignes de code, ~600 de tests.
- **Livré (#190)** : `domaines/factures/` complet, migration `0012_factures`, 2 mises en page (`tableau`,
  `formulaire`), 30 documents par défaut (un sur six est un avoir, ~15 % scannés, ~25 % d'écarts plantés,
  un doublon même numéro / autre montant), 7 fournisseurs fictifs dont un absent de la référence ; choix
  tranchés listés en §5.

#### P2-2 Contrôles techniques automobiles (`controle_technique`)

- **Types** : `CT_PERIODIQUE`, `CT_CONTRE_VISITE` (archétype composite).
- **Champs** :
  ```
  vehicule: immatriculation, vin, marque, modele, categorie, energie,
            date_premiere_immatriculation, kilometrage (Mesure: "km", "mi")
  centre: raison_sociale, numero_agrement, controleur, numero_agrement_controleur, adresse, ville
  date_controle, date_limite_contre_visite, controle_initial (contre-visite)
  resultat: FAVORABLE | DEFAVORABLE_MAJEURE | DEFAVORABLE_CRITIQUE   (written verdict)
  defaillances[]: code, libelle, gravite (MINEURE | MAJEURE | CRITIQUE), localisation
  ```
- **Validité** selon le résultat, calculée au versement par la règle écrite, jamais devinée.
- **Contrôle** : verdict écrit ↔ défaillance la plus grave (incohérence → revue) ; **kilométrage ≥ celui du
  dernier contrôle versé du même véhicule** (sinon bloquant) ; première immatriculation ≤ date ; agrément valide ;
  verdict ou défaillance illisible sur un scan → revue.
- **Référence** : `ref_centres_controle`, avec alias.
- **Tables** : `vehicules`, `centres_controle`, `ref_centres_controle`, `controles_techniques`, `defaillances` ;
  vue `v_controles_techniques`.
- Nomenclature des défaillances simplifiée et écrite par nous ; marques fictives ; immatriculations contenant I, O
  ou U (lettres exclues du système réel).
- **Taille** : ~1 300 lignes de code, ~700 de tests.
- **Livré (#194)** : `domaines/controle_technique/` complet, migration `0015_controle_technique` (après `0014_baux`), 2 mises en page
  (`tableau`, `formulaire`), 30 documents par défaut (historique par véhicule : contrôles périodiques, contre-visite
  après chaque résultat défavorable ; exactement 15 % scannés ; un véhicule sur sept importé, compteur en miles ; ~20 %
  d'écarts plantés), 5 centres fictifs dont un absent de la référence et un dont l'agrément expire au 31/03/2026,
  5 marques fictives ; choix tranchés listés en §5.

#### P2-3 Baux de location (`baux`)

- **Types** : `BAIL_VIDE`, `BAIL_MEUBLE`.
- **Champs** :
  ```
  bailleur: nom, identifiant, adresse
  locataires[]: nom
  logement: adresse, code_postal, ville, type, surface (Mesure), nb_pieces, lot
  date_signature, date_effet, duree (Mesure: "3 ans", "36 mois")
  loyer_hc (Mesure: "€/mois", "€/an"), charges (Mesure), modalite_charges (PROVISION | FORFAIT)
  depot_garantie (Mesure), indice_reference
  ```
- **Valeur** : loyer hors charges ramené au mois ; fin de bail = date d'effet + durée, calculée au versement.
- **Contrôle** : dépôt de garantie ≤ 1 mois (vide) ou 2 mois (meublé) ; durée minimale ; forfait de charges en bail
  vide signalé ; date d'effet cohérente ; loyer au m² plausible. Un écart est signalé, jamais corrigé.
- **Référence** : `ref_bailleurs`, alias des noms de SCI ; adresse appariée par `normalize_address` et
  `similarity`.
- **Tables** : `bailleurs`, `ref_bailleurs`, `baux`, `locataires_bail` ; vue `v_baux` (`date_fin`,
  `expire_dans_jours`, `loyer_m2`).
- **Piège** : un bail cite le DPE et l'ERP annexés ; le titre du bail a le poids le plus fort ; test de
  non-confusion.
- **Taille** : ~1 100 lignes de code, ~600 de tests.
- **Livré (#195)** : `domaines/baux/` complet, migration `0014_baux` (`down_revision` = 0012 en attendant la
  0013 du contrôle technique, enchaînement réglé à la fusion), 2 mises en page (`tableau`, `formulaire`),
  30 documents par défaut (~40 % meublés, ~15 % scannés, un quart des loyers écrits en « €/an », durées en
  « ans » ou en « mois », ~25 % d'écarts plantés), 6 bailleurs fictifs (SCI et foncière) dont un absent de la
  référence ; chaque bail cite en annexe le DPE, l'ERP et le CREP. Le cas « bail qui cite DPE et ERP » du
  corpus de non-confusion s'active et passe ; benchmark immobilier identique. Choix tranchés listés en §5.

### 3.3 Phase 3 : interface, questions, benchmark, vitrine GitHub

- **P3-1a Interface (API)** : `GET /api/domaines` ; paramètre `domaine` sur les rapports, la revue, le tableau de
  bord et les questions ; détail générique d'après le schéma et les libellés ; comptes par domaine.
- **P3-1b Interface (web)** : choix du domaine (question 2) ; libellés de types tirés de l'API ; dépôt
  « détection automatique » ou domaine choisi ; doublons et fusions pour l'immobilier seul ; captures.
- **P3-2 Questions** : ~15 exemples par vitrine, règles mock, `requetes.domaine`, retours et alias par domaine ;
  l'assistant (#133) cherche dans les passages de tous les domaines.
- **P3-3 Qualité** : une section par vitrine dans `resultats.md` (l'immobilier en tête, inchangé) ; un e2e
  factures (dépôt, revue avec alias de fournisseur, corrections en chaîne, question) ; captures par domaine.
- **P3-4 Chef** : README (accroche, tableau des 4 domaines, captures, « ajouter un domaine en 10 fichiers ») ;
  `SPEC.md` §1–2 ; `architecture.md` ; guide « ajouter un domaine » à la fin de ce document.

## 4. Risques

| Risque | Parade |
|---|---|
| Régression invisible en phase 1 (ordre des vérifications, un octet de prompt, ordre des champs Pydantic) | P1-0 d'abord ; déplacement sans réécriture ; schéma immobilier inchangé |
| Migrations cassées par un déplacement | `views.py` et son SQL restent ; rien d'importé par une migration n'est retiré |
| Reconstruction de `rapports` sous SQLite avec plusieurs vues | chaque migration recrée toutes les vues ; test montée/descente/montée sur les deux moteurs |
| Confusion de détection entre domaines | poids des titres, exclusions, corpus de non-confusion, domaine forçable au dépôt |
| Collision des chemins d'alias | racines propres à chaque domaine, test du registre |
| Import circulaire | règle d'import testée |
| Identifiant fictif qui coïncide avec un réel | formats invalides par construction, pied « document fictif » |
| Dérive vers un domaine interdit ou des noms réels | relecture du chef à chaque PR |
| Taille des lecteurs mock | 2–3 types par vitrine, lecteur de lignes codées réutilisé |
| Benchmark plus long | vitrines mesurées à part, `--n` réduit |
| Conflits entre équipes | un fichier, une équipe ; squelettes par le chef ; numéros de migration attribués au lancement |

## 5. Décisions d'Alexandre (11 déc)

1. **Nom** : on garde « DiagBase », avec l'accroche « moteur d'extraction fiable de documents normés ».
2. **Choix du domaine** : sélecteur global dans l'en-tête (Tous, Immobilier, Factures…), mémorisé, qui filtre
   tous les écrans ; le dépôt détecte le domaine tout seul par défaut.
3. **Démo `docker compose up`** : 200 diagnostics immobiliers et 30 documents par vitrine.

Tranché par le chef : option B pour le modèle ; clé `type_diagnostic` et table `types_diagnostic` conservées ;
identifiants fictifs invalides par construction ; pas d'écrans doublons/fusions pour les vitrines ; domaine
facultatif au dépôt ; l'immobilier reste la première section du benchmark.

Tranché par le chef pour les factures (#190, option la plus simple et prudente ; à revoir avec Alexandre) :
- **tout écart d'une facture est bloquant** (revue) : somme des lignes ≠ HT, HT + TVA ≠ TTC, taux de TVA
  inconnu (taux connus : 20, 10, 5,5, 2,1, 0 %), échéance antérieure à la date, signe (facture positive, avoir
  négatif), ligne illisible, même numéro chez le même fournisseur avec un autre total TTC. Tolérance : un
  centime. Rien n'est recalculé ni corrigé ;
- même numéro et même total TTC = le même document versé à nouveau : mise à jour, pas de doublon. Le
  versement refuse toujours un autre montant (rapport en erreur), même après une validation forcée ou quand
  les deux documents passent dans le même lot (le contrôle ne voit pas encore l'original) ;
- fournisseur absent de la référence : contrôle échoué (comme un diagnostiqueur inconnu), pas bloquant ;
- identité d'un fournisseur = son identifiant normalisé ; champs d'alias : raison sociale, identifiant, n° de
  TVA, ville ; référence `ref_fournisseurs` chargée depuis `fournisseurs.csv` ;
- chaque ligne porte un `code` imprimé (`L01`, lettre + 2 chiffres) qui l'apparie (`ListSpec("code", None)`) ;
  le lecteur mock lit les lignes par motif (le texte des PDF ne découpe pas une grille de facture en
  cellules : ses en-têtes ne sont pas des en-têtes de grille de `pdftext`) ; un code illisible à l'OCR
  (« Lot ») donne une ligne sans code et une alerte, jamais un code deviné ;
- montants stockés en euros avec leur signe (unités reconnues : €, EUR, euro(s), k€, kEUR) ;
- identifiants fictifs : 9 chiffres qui échouent au contrôle de Luhn, n° de TVA à clé décalée d'un ;
- la vue `v_factures` nomme le type `type_document` (la clé JSON reste `type_diagnostic`).

Tranché par le chef pour les baux (#195, option la plus simple et prudente ; à revoir avec Alexandre) :
- **tout écart d'un bail est bloquant** (revue), comme pour les factures : dépôt de garantie au-dessus de 1 mois
  de loyer hors charges (vide) ou 2 mois (meublé), durée inférieure à 36 mois (vide) ou 12 mois (meublé),
  forfait de charges dans un bail vide, prise d'effet antérieure à la signature, signature dans le futur, loyer
  au m² hors de 3 à 60 €/m²/mois (le contrôle figure dans la plausibilité, l'écart part en revue). Tolérance :
  un centime. Rien n'est corrigé. Règles simplifiées, **sans cas particuliers** (bail de 6 ans d'une personne
  morale, bail étudiant de 9 mois, forfait en colocation) : un tel bail part en revue, un humain tranche ;
- le schéma recopie le loyer et la durée **tels qu'écrits** (« 7 800 €/an », « 3 ans ») ; le versement les
  ramène au mois (`loyer_hc` en €/mois, `duree_mois`) et calcule `date_fin` = date d'effet + durée, au sens
  littéral (01/03/2026 + 3 ans = 01/03/2029 ; un 31 janvier + 1 mois = le dernier jour de février). Une durée qui
  ne fait pas un nombre entier de mois est refusée au versement ;
- identité d'un bailleur = son identifiant normalisé (obligatoire, bloquant s'il manque : les bailleurs de la
  démo sont tous des sociétés) ; champs d'alias : nom, identifiant, adresse ; référence `ref_bailleurs` chargée
  depuis `bailleurs.csv` ; bailleur absent de la référence : contrôle échoué, non bloquant ;
- adresse du bailleur : identique une fois passée par `normalize_address` (« bd » = « boulevard »), sinon
  `similarity` ≥ 0,8 **avec les mêmes numéros** (« 12 » et « 14 » ne sont jamais la même adresse) ; sinon
  désaccord à arbitrer ;
- identité d'un bail = (bailleur, logement, date d'effet), le logement étant `cle_identite_bien` (adresse
  normalisée, code postal, lot) : le même bail versé à nouveau est mis à jour (locataires réécrits), jamais
  dupliqué, même avec un autre loyer (une relecture du même bail, pas un autre document) ;
- les locataires sont une liste appariée par `nom` (`ListSpec("nom", None)`), imprimés sur une ligne séparés
  par « ; » ; la modalité des charges est un vocabulaire `PROVISION | FORFAIT` (« AUTRE: … » accepté) ;
- détection : le titre du bail (ligne qui commence par « Contrat de location » ou « Bail d'habitation »)
  pèse 50, plus que le score maximal d'un type immobilier (3 × 12 + 3 × 4 = 48), pour qu'aucune citation des
  annexes ne l'emporte ; « meublé » est lu sur la même ligne que le titre ;
- unités propres au domaine (`loyer_bail` en €/mois, `montant_bail` en €, `duree_bail` en mois,
  `surface_bail` en m²) pour ne jamais heurter celles des autres domaines ; la vue nomme le type
  `type_document` et calcule `expire_dans_jours` et `loyer_m2`.

Tranché par le chef pour les contrôles techniques (#194, option la plus simple et prudente ; à revoir avec
Alexandre) :
- **verdict et défaillances sous `resultat`** : `resultat.verdict` (résultat écrit) et `resultat.defaillances[]`
  (`ListSpec("code", "gravite")`), comme tous les verdicts et listes du cœur : l'audit des verdicts et le blocage
  des verdicts illisibles s'appliquent sans changer le cœur. Deux points d'accroche dans `quality/` : la clé
  `defaillances` de `CLES_LISTES` (une gravité illisible cesse de bloquer quand le relecteur la saisit) et le
  libellé « gravité de la défaillance {cle} » (empreinte `libelles/verdicts_listes` régénérée) ;
- **tout écart est bloquant** (revue), rien n'est corrigé : verdict écrit ≠ défaillance la plus grave (aucune ou
  mineures → favorable ; majeure → défavorable majeure ; critique → défavorable critique), gravité illisible,
  première immatriculation après le contrôle, date limite de contre-visite avant le contrôle, contrôle initial
  après la contre-visite, code hors nomenclature, n° d'agrément mal formé (centre `Z56C014`, contrôleur
  `Z56T0231`), agrément du centre expiré à la date du contrôle, VIN mal formé (17 caractères sans I ni O : l'OCR
  lit O pour 0 ou Q), clé de contrôle du VIN fausse (9e caractère, règle fictive écrite par nous : poids impairs
  modulo 34, tout caractère mal lu change la clé ; l'OCR lit S pour 5, B pour 8) ou immatriculation hors
  `AA-123-AA`, verdict absent ;
- **kilométrage** : comparé à tous les contrôles versés du même véhicule (VIN normalisé) : un contrôle antérieur
  avec plus de km ou postérieur avec moins est bloquant. Le versement refuse toujours (rapport en erreur), même
  après une validation forcée ou quand les deux contrôles passent dans le même lot ;
- **validité calculée au versement** par la règle écrite (`types.date_validite`) : favorable → 24 mois ;
  contre-visite favorable → 24 mois après le contrôle initial (inconnue si sa date n'est pas imprimée) ;
  défavorable majeure → 2 mois ; défavorable critique → le jour du contrôle ; verdict absent ou illisible →
  inconnue (`NULL`), jamais devinée. La vue expose `date_validite`, `est_valide` et `expire_dans_jours`, ce qui
  réutilise le détecteur de validité générique des questions ;
- identité : véhicule = VIN normalisé ; centre = n° d'agrément normalisé ; contrôle = (véhicule, type, date) ;
  le même contrôle versé à nouveau est mis à jour. Centre absent de la référence : contrôle échoué, non
  bloquant. Champs d'alias : raison sociale, n° d'agrément, ville du centre ; référence `ref_centres_controle`
  (avec `agrement_fin`) chargée depuis `centres_controle.csv` ;
- lecteur mock des défaillances **par motif** dans la section « Défaillances constatées » : cellules de grille
  (les en-têtes `Code | Libellé | Localisation` sont déjà dans `pdftext.GRID_HEADERS`, la gravité finit la
  dernière cellule), séparateurs « - », ou ligne d'un seul tenant sur un scan (la localisation n'est séparée que
  si elle est l'une de celles que nos documents écrivent). Verdict et gravité acceptés seulement s'ils sont
  exactement une forme écrite, sinon vides avec alerte « verdict illisible » ; code illisible → vide avec
  alerte, jamais deviné ;
- kilométrage stocké en km (unités : km, mi, miles) ; marques, centres et contrôleurs fictifs ; immatriculations
  avec I, O ou U ; VIN commençant par « ZQ » avec notre clé ; nomenclature `D01`–`D18` écrite par nous.

Décidé par Alexandre (23 déc, #219, option A pour les quatre domaines) : **mode sans référence et référence
apprise par la revue**.
- Registre vide : le critère « concordance avec la référence » n'ajoute aucun contrôle pour l'entité (diagnostiqueur,
  bien, fournisseur, centre de contrôle, bailleur) ; s'il n'en reste aucun, le critère est non applicable et son
  poids va aux autres critères, comme le moteur le fait déjà. Jamais bloquant pour cette seule raison. L'évaluation
  porte `non_verifie_registre` (clé absente quand tout est vérifié : les évaluations avec référence ne changent pas),
  exposé par `GET /api/rapports/{id}/score` et affiché « Non vérifié contre un registre » dans la fiche et la revue.
  Les autres contrôles du critère restent (numéro de facture déjà versé, kilométrage).
- Immobilier : chaque registre compte seul (#171) ; `is_loaded` regarde les deux tables, lignes chargées seulement.
- Référence apprise : à la validation d'un rapport par un relecteur, les entités inconnues entrent dans la table de
  référence du domaine avec `provenance = apprise`, `appris_le`, `appris_par`, `appris_rapport_id` (migration
  `0022_reference_apprise`). Un bien appris est nommé `APPRIS-<n° du rapport>`. La date de fin de certification ou
  d'agrément n'est jamais imprimée : laissée vide, jamais devinée, et le contrôle de validité n'est alors pas fait.
- Un rechargement du CSV remplace les lignes chargées seulement ; une ligne chargée remplace une ligne apprise de même
  clé ; une ligne apprise n'écrase jamais rien.
- Écran admin « Références apprises » : consulter, corriger, retirer (lignes apprises seulement : une ligne chargée se
  corrige dans le fichier), exporter en CSV au format du fichier (rechargeable tel quel).

Choix prudents pris par l'équipe Contrôle en l'absence de réponse (à revoir avec Alexandre) :
- **rien n'est appris dans un registre officiel** (au moins une ligne chargée depuis le CSV) : une entité absente du
  registre officiel reste suspecte (contrôle échoué, comme avant), un relecteur ne peut pas la blanchir ; dans un
  registre officiel, les lignes apprises plus anciennes sont ignorées ;
- **registre appris seulement** (aucune ligne chargée) : une entité connue est comparée (désaccord = arbitrage, comme
  avec un CSV) ; une entité absente est « non vérifiée », pas en échec (nouvelle, pas fausse) ;
- **rien n'est appris d'une validation forcée**, ni d'un rapport qui ne serait pas valide après les décisions du
  relecteur (erreur bloquante ou score sous le seuil) : un document qui a d'autres erreurs n'apprend rien ;
- rien n'est appris d'un rapport validé sans humain.

## 6. Ajouter un domaine

Exemple suivi : les **factures fournisseurs** (#190), le premier domaine vitrine. Les baux (#195) ont suivi
la même recette sans toucher au cœur : un dossier, une migration, une ligne dans le registre, des tests.
Ordre de grandeur pour un domaine de deux types : 2 300 à 2 700 lignes de code, générateur de démo compris,
et 1 000 à 1 400 lignes de tests.

### 6.1 Le dossier du domaine

`diagbase/domaines/factures/` (chaque fichier appartient à une équipe, voir §2.1 et `CLAUDE.md`) :

| Fichier | Équipe | Contenu (factures) |
|---|---|---|
| `types.py` | Données | `TYPES_DOCUMENT` (`FACTURE`, `AVOIR` : `DocumentType` avec schéma, champs obligatoires, champ date, unité, règle de validité éventuelle), `LISTS` (`{"lignes": ListSpec("code", None)}`), `VERDICTS` (aucun), taux de TVA connus |
| `schemas.py` | Extraction | modèles Pydantic de la sortie de l'IA (`ExtractionFacture`, `ExtractionAvoir`), sur la base commune `CommonExtraction` (synthèse, confiance, extrait justificatif, alertes) et les briques de `extraction/champs.py` (`Nombre`, `DateFr`, `Mesure`, vocabulaires) |
| `extraction.py` | Extraction | `EXTRACTION` (`ExtractionSpec`) : phrase d'introduction et consignes du prompt, motifs de détection (le titre pèse ≥ 10), lecteur mock déterministe, libellés de lecture et formes écrites réutilisés par la localisation |
| `controle.py` | Contrôle | `QUALITY` (`QualitySpec`) : champs d'alias et de revue, libellés des champs, unités propres au domaine, erreurs bloquantes, cohérence (somme des lignes, HT + TVA, taux, échéance, signe, même numéro), concordance avec `ref_fournisseurs`, plausibilité |
| `versement.py` | Pipeline | `COMMIT` (`CommitSpec`) : écrit une extraction validée dans les tables, avec la clé d'identité (fournisseur, numéro) ; un second versement met à jour, ne duplique jamais ; rend la ligne du journal |
| `modeles.py` | Données | tables SQLAlchemy 2 (`Mapped[...]`) : `fournisseurs`, `ref_fournisseurs`, `factures`, `lignes_facture` |
| `vue.py` | Données | `VIEW` (`ViewSpec`) : SQL versionné de `v_factures` pour SQLite et PostgreSQL, description de chaque colonne donnée à l'IA |
| `colonnes.py` | Interface | `COLUMN_LABELS` : intitulé français de chaque colonne de la vue |
| `tableau.py` | Interface | l'indicateur du domaine sur l'accueil, sur les documents versés ; à inscrire dans `diagbase/api/indicateurs.py` |
| `questions.py` | Questions | `QUESTIONS` (`QuestionSpec`) : sujet, ~15 exemples, colonnes du dictionnaire, du mode expert et des dates, détecteurs du traducteur mock |
| `reference.py` | Données | `REFERENCE` (`ReferenceSpec`) : charge `fournisseurs.csv` dans `ref_fournisseurs`, dit si la référence est chargée (sinon le contrôle échoue, fermé par défaut) |
| `benchmark.py` | Qualité | `BENCHMARK` (`BenchmarkSpec`) : tolérance de comparaison, contrôles des lignes versées, textes du rapport |
| `demo/` | Données | `DEMO` (`DemoSpec`) : générateur à graine fixe, deux mises en page (`layouts.py`), Word et scans, vérité terrain `verite.json` (valeurs écrites et canoniques), `reference/fournisseurs.csv` avec fautes volontaires |
| `__init__.py` | Chef | assemblage seul : `DOMAIN = Domain(code="factures", libelle="Factures fournisseurs", ...)` |

Règle d'import (testée par `tests/chef/test_domaines.py`) : un module de domaine n'importe que des modules
feuilles (`*/domaine.py`, `extraction/champs.py`, `normalisation`, `unites`, `models`, `db`), jamais un
service. Les données restent synthétiques : noms, villes et marques inventés, identifiants invalides par
construction (identifiant fournisseur de 9 chiffres qui échoue au contrôle de Luhn, clé de TVA décalée d'un).

### 6.2 La migration

Une migration par domaine, prise à la suite de la tête Alembic au moment de lancer l'issue
(`alembic/versions/0012_factures.py`) : création des tables et index, `CREATE VIEW` par
`view_sql(dialecte, 1)` importé de `vue.py` (la version 1 de la vue est figée dans la migration), puis
`create_readonly_role(...)` pour que le rôle en lecture seule lise la nouvelle vue. `downgrade()` supprime la
vue puis les tables. Une migration fusionnée ne change jamais ; une nouvelle version de la vue passe par une
nouvelle migration.

### 6.3 L'enregistrement

Une ligne dans `diagbase/domaines/__init__.py` :

```python
DOMAINES: dict[str, Domain] = {
    d.code: d for d in (immobilier.DOMAIN, factures.DOMAIN, baux.DOMAIN, controle_technique.DOMAIN)
}
```

L'ordre du registre est celui des listes, du sélecteur et du benchmark (l'immobilier en tête). Dès cette
ligne, le cœur prend le domaine en compte : détection et découpage, prompt et schéma JSON, lecteur mock,
localisation, moteur qualité, alias et revue, versement, `diagbase init` (types et référence), dépôt avec
`domaine=factures` ou dans `inbox/factures/`, `GET /api/domaines` et le sélecteur de l'interface, le détail
générique d'un document, les questions sur `v_factures`, `diagbase demo --domaine factures`, le benchmark.

### 6.4 Les tests

- `tests/domaines/factures/` : contrat (enregistrement, schémas, chaque module importable seul,
  identifiants fictifs), extraction mock, contrôles, versement (clé d'identité, mise à jour), vue, questions,
  démo ;
- les tests du registre (`tests/chef/test_domaines.py`) vérifient pour tous les domaines : codes de type
  uniques, un schéma, une consigne et un motif de titre par type, un libellé pour tout chemin cité, une
  description et un intitulé pour toute colonne de vue, des champs d'alias sans chevauchement entre domaines,
  la règle d'import ;
- quelques tests existants listent les domaines ou les vues à la tête Alembic et s'ajustent d'une ligne
  (`tests/chef/test_domaines.py`, `tests/donnees/test_socle_domaine.py`, `tests/donnees/test_vue_immobilier.py`,
  `tests/pipeline/test_depot_domaine.py`, `tests/qualite/test_benchmark_domaines.py`) ;
- les empreintes de non-régression de l'immobilier (`tests/qualite/empreintes.json`) ne bougent pas.

### 6.5 Le corpus de non-confusion

`tests/qualite/test_non_confusion.py` génère quelques documents de chaque domaine enregistré (texte, scans,
Word) et vérifie que la détection range chacun dans son domaine, ou nulle part (un type non reconnu part en
revue : ce n'est pas une confusion). Un nouveau domaine est couvert sans rien écrire. S'y ajoutent des cas
difficiles écrits à la main, actifs dès que leur domaine est enregistré : un DPE qui cite le bail et les
factures, un bail qui cite le DPE et l'ERP annexés (titre du bail de poids 50, au-dessus du score maximal 48
d'un type immobilier). Un domaine dont les documents citent ceux d'un autre y ajoute son cas.

### 6.6 Le benchmark

```bash
python scripts/benchmark.py --domaine factures --n-vitrine 30
```

Le domaine a sa section dans `docs/resultats.md` et sa ligne dans le tableau de synthèse : champs exacts par
source et par type, localisation, validation automatique, revue simulée avec alias, exactitude de la base
finale, coût. Les lignes d'une liste sont appariées par la clé déclarée dans `Domain.lists`. Vérifier que
l'immobilier n'a pas bougé :

```bash
python scripts/compare_resultats.py --domaine immobilier avant.md docs/resultats.md
```

Enfin : une ligne dans le tableau du README et la section du domaine dans ce document (§3.2) avec ses choix
tranchés (§5).
