# Architecture

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Entrées
        U[Relecteur<br/>navigateur] -->|dépôt PDF / Word| W
        D[(Dossier surveillé)] -->|scan| WK
    end
    subgraph Application["Application FastAPI (diagbase.main)"]
        W[Interface React<br/>web/ servie sous /app/] -->|JSON| A
        A[API JSON<br/>diagbase/api] --> S
        S[Services<br/>pipeline · revue · requêtes · ops]
        AS[Assistant<br/>diagbase/assistant]
        A --> AS
        AS -->|aide| G[Guide utilisateur]
        AS -->|documents| P[Recherche plein texte<br/>diagbase/passages]
        AS -->|chiffres| S
        R{Rôles<br/>diagbase/auth}:::role
        A -.-> R
    end
    subgraph Workers["Workers (diagbase worker)"]
        WK[Boucle des workers<br/>+ watchdog + rejeu des alias]
        WK --> X[Extraction<br/>texte · OCR · type · IA · localisation]
        WK --> Q[Moteur qualité<br/>score pondéré · référence · alias]
        WK --> V[Versement<br/>tables du domaine]
    end
    REG[Registre des domaines<br/>diagbase/domaines] -.-> X
    REG -.-> Q
    REG -.-> V
    REG -.-> S
    X -->|litellm| LLM[(Modèle d'IA<br/>ou mock déterministe)]
    S --> PG[(PostgreSQL<br/>tables + vue)]
    P --> PG
    WK --> PG
    S -->|rôle lecture seule<br/>statement_timeout| VUE[[une vue par domaine<br/>v_diagnostics_complets, v_factures…]]
    VUE --- PG
    classDef role fill:#fbefe0,stroke:#a85a06;
```

- Le **web** et l'**API** partagent les mêmes services ; aucun ne contient de logique métier.
- Les **workers** tournent dans un processus séparé (`diagbase worker`, service `worker` de
  Docker Compose) ou, pour une démo locale, dans le processus web
  (`DIAGBASE_EMBEDDED_WORKER=true`). Il n'y a pas de Redis : la file est la table `rapports`
  elle-même, réclamée par `SELECT … FOR UPDATE SKIP LOCKED`.
- Les **questions en langage naturel** ne lisent que la vue du domaine choisi (`v_diagnostics_complets`,
  `v_factures`, `v_baux`, `v_controles_techniques`), une seule par question, via une connexion distincte au
  rôle PostgreSQL `diagbase_lecture` (SELECT sur les vues seulement).
- Tout ce qui est propre à un domaine (types, schémas, motifs, contrôles, versement, vue, questions, démo) est
  lu par le **registre des domaines** ; le reste du code ne connaît aucun domaine (section suivante).
- L'**assistant** n'a pas de source propre : il choisit le guide, les passages des documents ou le
  module de questions, et ne répond qu'à partir de ce qu'il a trouvé (voir plus bas).

## Domaines

```mermaid
flowchart LR
    subgraph Registre["diagbase/domaines/__init__.py"]
        DOM["DOMAINES<br/>immobilier · factures · baux · controle_technique"]
    end
    subgraph Dossier["diagbase/domaines/factures/ (un fichier, une équipe)"]
        T[types.py<br/>Données] --- SC[schemas.py<br/>extraction.py<br/>Extraction]
        SC --- C[controle.py<br/>Contrôle]
        C --- VE[versement.py<br/>Pipeline]
        VE --- VU[vue.py · modeles.py<br/>reference.py · demo/<br/>Données]
        VU --- QU[questions.py<br/>Questions]
        QU --- CO[colonnes.py<br/>Interface]
        CO --- BE[benchmark.py<br/>Qualité]
    end
    Dossier -->|"DOMAIN = Domain(...)"| DOM
    DOM --> CORE[Cœur générique<br/>détection · prompt · lecteur mock · localisation<br/>qualité · revue · versement · questions · API · CLI · benchmark]
```

- **Contrat** (`diagbase/domaines/contrat.py`) : un domaine est une dataclass figée `Domain` (code, libellé,
  types `DocumentType`, listes `ListSpec`, verdicts, vue `ViewSpec`, référence `ReferenceSpec`, libellés des
  colonnes), plus une partie par équipe, décrite **dans le dossier de cette équipe** : `ExtractionSpec`
  (`extraction/domaine.py`), `QualitySpec` (`quality/domaine.py`), `CommitSpec` (`pipeline/domaine.py`),
  `QuestionSpec` (`nlsql/domaine.py`), `DemoSpec` (`demo/domaine.py`), `BenchmarkSpec`
  (`benchmark_domaine.py`). Détail des champs : [domaines.md](domaines.md) §2.2.
- **Registre** (`diagbase/domaines/__init__.py`) : un dictionnaire écrit à la main, l'immobilier en tête ;
  `get_domain(code)`, `domain_of_type(code_type)`, `all_types()`. Pas de plugin chargé dynamiquement, pas de
  décorateur. Le cœur lit le registre **dans ses fonctions**, jamais au chargement d'un module.
- **Règle d'import** (testée par `tests/chef/test_domaines.py`) : un module de domaine n'importe que des
  modules feuilles (les `*/domaine.py`, `extraction/champs.py`, `normalisation`, `unites`, `models`, `db`),
  jamais un service : pas d'import circulaire.
- **Données** : tables communes (`rapports`, `journal`, `alias`…) et tables propres à chaque domaine, avec
  une vue par domaine créée par la migration du domaine ; `rapports.domaine` et `types_diagnostic.domaine`
  rattachent un document et un type à leur domaine.
- **Dépôt** : le domaine est détecté avec le type (motifs de tous les domaines, le titre pèse le plus), ou
  choisi au dépôt (paramètre `domaine`, sous-dossier `inbox/<domaine>/`), ce qui limite la détection à ce
  domaine. Le corpus de non-confusion (`tests/qualite/test_non_confusion.py`) vérifie qu'aucun document n'est
  rangé dans un autre domaine.
- **Sélecteur** : l'en-tête de l'interface propose « Tous » et chaque domaine (`GET /api/domaines`, avec
  types et comptes) ; le choix est mémorisé dans le navigateur et passé en paramètre `domaine` aux rapports,
  à la revue, au tableau de bord et aux questions. Le détail d'un document est construit côté serveur
  d'après le schéma et les libellés du domaine ; les vitrines n'ont aucun code propre dans `web/`.
- Ajouter un domaine : [domaines.md](domaines.md) §6.

## Du dépôt à la revue

```mermaid
flowchart TD
    F[Fichier déposé] --> E{PDF à plusieurs<br/>diagnostics ?}
    E -->|oui| L[Liasse<br/>une ligne liasses]
    L --> R1[Un rapport par diagnostic<br/>liasse_id + pages]
    E -->|non| R2[Un rapport]
    R1 --> X
    R2 --> X[Extraction<br/>texte · OCR redressé · IA]
    X --> POS[Localisation<br/>Rapport.positions]
    X --> PAS[Passages<br/>index plein texte]
    POS --> QL[Moteur qualité]
    QL --> CF[Confiance par champ<br/>calculée à l'affichage]
    CF --> REV[Écran de revue<br/>zones encadrées]
    REV --> H[(historique_valeurs)]
```

- **Découpage des liasses** (`diagbase/extraction/decoupage.py`, appelé par `pipeline/depot.py`) :
  chaque page est classée sur son propre texte (titre de rapport en haut de page, page de garde,
  sommaire), puis les pages consécutives d'un même type forment un segment. Pour un scan, le haut de
  page est redressé avant l'OCR. Deux segments ou plus → une ligne `liasses` et un rapport par
  diagnostic (`liasse_id`, `pages_liasse_debut`, `pages_liasse_fin`) ; sinon le fichier reste un
  rapport.
- **Localisation** (`diagbase/extraction/localisation.py`) : pour chaque valeur non nulle et pour
  l'extrait justificatif, on cherche les mots qui la portent (mots pdfplumber pour une page texte,
  mots tesseract pour un scan, en points PDF). Le résultat va dans `Rapport.positions` ; une valeur
  introuvable n'a pas de zone (rien n'est deviné). Un document Word n'a pas de positions.
- **Confiance par champ** (`diagbase/quality/confiance.py`) : calculée à la demande, rien n'est
  stocké, à partir de la valeur extraite, de sa position et des contrôles déjà faits par le moteur
  qualité. Niveaux `sure`, `a_verifier`, `douteuse`, chacun avec sa raison ; la revue montre les plus
  douteux d'abord.
- **Verdict illisible** : un verdict que la lecture ne permet pas d'établir reste vide ; le rapport
  part en revue avec l'alerte « verdict illisible » au lieu d'être deviné.
- **Historique des valeurs** (`diagbase/historique.py`, table `historique_valeurs`) : tout code qui
  change une valeur extraite (décision de revue, alias, fusion, nouvelle extraction, action
  d'administration) appelle `noter_changement` ou `noter_differences` dans la même transaction. Les
  lignes ne sont qu'ajoutées : le modèle refuse modification et suppression.
- **Verrou pdfium** (`diagbase/pdfium_verrou.py`) : pdfium (via pypdfium2) n'est pas sûr entre
  threads. L'API rend les pages de revue dans le pool de threads de FastAPI pendant qu'un worker
  intégré peut lire des scans ; tout appel à pdfium passe donc par un verrou unique du processus
  (`with PDFIUM:`), réentrant.

## Assistant et recherche plein texte

```mermaid
flowchart LR
    Q[Question] --> RT{routage<br/>règles ordonnées}
    RT -->|comment, où trouver…| AI[Aide<br/>sections du guide]
    RT -->|que dit le rapport…| DOC[Documents<br/>rechercher_passages]
    RT -->|combien, liste…| SQL[Questions → SQL<br/>nlsql.service.ask]
    AI --> SRC[Sources numérotées]
    DOC --> SRC
    SRC -->|sans clé d'IA| AFF[Les 3 meilleures sources, surlignées]
    SRC -->|avec clé d'IA| RED[Réponse courte<br/>phrase sans citation retirée]
```

- **Routage** (`diagbase/assistant/routage.py`) : des règles simples, essayées dans l'ordre ; la
  raison du choix est affichée et l'utilisateur peut forcer une autre source.
- **Rédaction** (`diagbase/assistant/redaction.py`) : avec une clé d'IA, le modèle reçoit des
  sources numérotées et doit citer `[n]` à chaque phrase ; une phrase sans citation valide est
  supprimée, et s'il ne reste rien on affiche les sources. Sans source, pas de réponse.
- **Passages** (`diagbase/passages.py`, table `passages`) : un document est coupé en paragraphes ou
  lignes de tableau, avec les cadres de leurs lignes dans le PDF ; ils sont reconstruits à chaque
  extraction (`indexer_rapport`, appelé par le worker) ou sur demande
  (`diagbase passages --reconstruire`). `rechercher_passages` est le seul point d'entrée :
  `websearch_to_tsquery` avec racines françaises et accents ignorés sous PostgreSQL, FTS5 sous SQLite.
- **Aide contextuelle** : le bouton « ? » de l'en-tête (ou la touche `?`) ouvre un panneau propre à
  l'écran courant (`web/src/aide/`) ; le guide complet (`docs/guide-utilisateur.md`) est servi par
  `GET /api/aide/guide-utilisateur` et découpé en sections par l'assistant
  (`diagbase/assistant/guide.py`).

## Machine à états d'un rapport

```mermaid
stateDiagram-v2
    [*] --> DISCOVERED: dépôt (API, page, dossier surveillé)
    DISCOVERED --> EXTRACTING: worker d'extraction
    EXTRACTING --> EXTRACTED: texte + OCR + IA
    EXTRACTING --> DISCOVERED: watchdog (délai dépassé)
    EXTRACTED --> PARSED: JSON valide au schéma du type
    EXTRACTED --> DISCOVERED: structure invalide, retry_structure < 3
    EXTRACTED --> REVIEW_REQUIRED: retry_structure = 3
    PARSED --> VALIDATED: score ≥ seuil et 0 erreur bloquante
    PARSED --> DISCOVERED: données insuffisantes, retry_donnees < 3
    PARSED --> REVIEW_REQUIRED: retry_donnees = 3 (ou déjà revu par un humain)
    VALIDATED --> COMMITTED: versement
    VALIDATED --> ERROR: échec technique du versement
    ERROR --> VALIDATED: relance du versement
    ERROR --> DISCOVERED: fichier corrigé redéposé
    REVIEW_REQUIRED --> PARSED: décision humaine (ou propagation d'un alias)
    REVIEW_REQUIRED --> DISCOVERED: relance / fichier redéposé
    REVIEW_REQUIRED --> REJECTED: rejet motivé
    REJECTED --> DISCOVERED: fichier redéposé
    COMMITTED --> ARCHIVED: archivage
```

Chaque transition passe par `diagbase.pipeline.states.transition()`, qui refuse toute
transition absente du tableau ci-dessus et écrit une ligne dans `journal` (état avant, état
après, acteur, détail). Les transitions `ERROR → DISCOVERED` et `REJECTED → DISCOVERED`
(redépôt d'un fichier) complètent la spécification ; voir [choix techniques](choix-techniques.md).

## Boucle d'apprentissage de la revue

```mermaid
sequenceDiagram
    actor R as Relecteur
    participant UI as Écran de revue
    participant S as review.service
    participant DB as Base
    R->>UI: « Garder la référence et mémoriser la variante »
    UI->>S: apply_decisions()
    rect rgb(227, 240, 238)
    note over S,DB: Étape 1 — une transaction, obligatoire
    S->>DB: JSON corrigé, alias, décision, rapport → PARSED, journal
    end
    rect rgb(251, 239, 224)
    note over S,DB: Étape 2 — bonus, bornée (200 rapports, 10 s)
    S->>DB: pré-filtre SQL des rapports en revue concernés
    loop chaque rapport non verrouillé
        S->>DB: alias appliqués, re-notation, sortie de revue si valide
    end
    end
    S-->>UI: « N autres rapports corrigés grâce à votre décision »
    note over S: si l'étape 2 échoue : étape 1 conservée,<br/>avertissement explicite, rejeu en tâche de fond
```

## Modèle de données

Tables du cœur et du domaine immobilier ci-dessous ; chaque vitrine a ses propres tables sur le même modèle
(entité émettrice, référence, document, lignes, une vue), listées dans [SPEC.md](SPEC.md) §2.

```mermaid
erDiagram
    rapports ||--o{ diagnostics : produit
    biens ||--o{ diagnostics : concerne
    diagnostiqueurs ||--o{ diagnostics : signe
    types_diagnostic ||--o{ diagnostics : type
    diagnostics ||--o{ points_controle : composite
    diagnostics ||--o{ mesures : valeurs
    rapports ||--o{ journal : trace
    rapports ||--o{ scores_historique : notes
    rapports ||--o{ decisions_revue : décisions
    alias ||--o{ decisions_revue : née_de
    liasses ||--o{ rapports : découpée_en
    rapports ||--o{ passages : texte
    rapports ||--o{ historique_valeurs : changements
    diagnostics {
        int bien_id "clé d'identité (1/4)"
        string type_diagnostic "clé d'identité (2/4)"
        date date_visite "clé d'identité (3/4)"
        int diagnostiqueur_id "clé d'identité (4/4)"
        date date_validite "calculée par la règle du type"
        bool validite_illimitee
        string archetype "binaire | valeur | composite"
    }
    biens {
        string cle_identite "adresse normalisée + CP + lot"
    }
    rapports {
        string empreinte_sha256 "unique"
        string statut
        int retry_structure
        int retry_donnees
        int liasse_id "si issu d'une liasse"
        json positions "zones de chaque valeur"
    }
```

Tables de la base de référence (chargées depuis les CSV) : `ref_biens`,
`ref_diagnostiqueurs`. Autres tables : `utilisateurs`, `requetes` (journal des questions),
`retours_requetes` et `dictionnaire_alias` (retours sur les réponses), `brouillons_revue`,
`fusions` (annulation des fusions), `parametres` (seuil réglé par l'administrateur, battement
des workers). Détail : [modèle de données](modele.md).

## Arborescence du code

| Dossier | Rôle |
|---|---|
| `diagbase/domaines/` | contrat et registre des domaines (`DOMAINES`, `all_types()`, `domain_of_type()`) et un dossier par domaine (`immobilier/`, `factures/`, `baux/`, `controle_technique/` : types, schémas, lecteur mock, contrôles, versement, tables, vue, questions, colonnes, référence, démo, benchmark) ; voir [domaines.md](domaines.md) |
| `diagbase/pipeline/` | états, workers, dépôt, versement par le registre |
| `diagbase/extraction/` | texte PDF et Word, OCR redressé, découpage des liasses, détection du type, prompts, routage vers le schéma du type, fournisseurs IA, outils du lecteur mock, localisation |
| `diagbase/quality/` | moteur qualité générique (il appelle les contrôles du domaine), alias, confiance par champ, dérive |
| `diagbase/review/` | revue humaine, propagation, triage, brouillon, validation forcée |
| `diagbase/nlsql/` | traduction, garde-fou, exécution lecture seule, variantes, export, mode expert |
| `diagbase/assistant/` | routage, guide découpé, recherche de passages, réponse citée |
| `diagbase/passages.py` | passages des documents et recherche plein texte |
| `diagbase/historique.py` | historique des valeurs extraites (ajout seul) |
| `diagbase/pdfium_verrou.py` | verrou unique autour de pdfium |
| `diagbase/api/` | API JSON (rôles vérifiés ici) ; sert aussi l'interface construite sous `/app/` |
| `web/` | interface React 19 + TypeScript + Vite (aucune règle métier ni contrôle de droits) ; aide « ? » par écran dans `web/src/aide/` |
| `diagbase/demo/` | données synthétiques : aides PDF, assemblage, scans, rendu Word, `DemoSpec` (le générateur de chaque domaine est dans `domaines/<code>/demo/`) |
| `diagbase/benchmark.py`, `benchmark_domaine.py` | mesure de bout en bout par domaine (`scripts/benchmark.py --domaine`), `BenchmarkSpec` |
| `alembic/` | migrations (dont la vue et le rôle lecture seule) |
