# Architecture

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Entrées
        U[Relecteur<br/>navigateur] -->|dépôt PDF| W
        D[(Dossier surveillé)] -->|scan| WK
    end
    subgraph Application["Application FastAPI (diagbase.main)"]
        W[Interface React<br/>web/ servie sous /app/] -->|JSON| A
        A[API JSON<br/>diagbase/api] --> S
        S[Services<br/>pipeline · revue · requêtes · ops]
        R{Rôles<br/>diagbase/auth}:::role
        A -.-> R
    end
    subgraph Workers["Workers (diagbase worker)"]
        WK[Boucle des workers<br/>+ watchdog + rejeu des alias]
        WK --> X[Extraction<br/>texte · OCR · type · IA]
        WK --> Q[Moteur qualité<br/>score pondéré · référence · alias]
        WK --> V[Versement<br/>clés d'identité]
    end
    X -->|litellm| LLM[(Modèle d'IA<br/>ou mock déterministe)]
    S --> PG[(PostgreSQL<br/>tables + vue)]
    WK --> PG
    S -->|rôle lecture seule<br/>statement_timeout| VUE[[v_diagnostics_complets]]
    VUE --- PG
    classDef role fill:#fbefe0,stroke:#a85a06;
```

- Le **web** et l'**API** partagent les mêmes services ; aucun ne contient de logique métier.
- Les **workers** tournent dans un processus séparé (`diagbase worker`, service `worker` de
  Docker Compose) ou, pour une démo locale, dans le processus web
  (`DIAGBASE_EMBEDDED_WORKER=true`). Il n'y a pas de Redis : la file est la table `rapports`
  elle-même, réclamée par `SELECT … FOR UPDATE SKIP LOCKED`.
- Les **questions en langage naturel** ne lisent que la vue `v_diagnostics_complets`, via une
  connexion distincte au rôle PostgreSQL `diagbase_lecture` (SELECT sur la vue seulement).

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
    }
```

Tables de la base de référence (chargées depuis les CSV) : `ref_biens`,
`ref_diagnostiqueurs`. Autres tables : `utilisateurs`, `requetes` (journal des questions),
`parametres` (seuil réglé par l'administrateur, battement des workers).

## Arborescence du code

| Dossier | Rôle |
|---|---|
| `diagbase/pipeline/` | états, workers, dépôt, versement |
| `diagbase/extraction/` | texte PDF, OCR, détection du type, prompts, fournisseurs IA, mock |
| `diagbase/quality/` | moteur qualité, alias |
| `diagbase/review/` | revue humaine, propagation, triage, validation forcée |
| `diagbase/nlsql/` | traduction, garde-fou, exécution lecture seule, variantes, export, mode expert |
| `diagbase/api/` | API JSON (rôles vérifiés ici) ; sert aussi l'interface construite sous `/app/` |
| `web/` | interface React 19 + TypeScript + Vite (aucune règle métier ni contrôle de droits) |
| `diagbase/demo/` | générateur de données synthétiques |
| `diagbase/benchmark.py` | mesure de bout en bout (`scripts/benchmark.py`) |
| `alembic/` | migrations (dont la vue et le rôle lecture seule) |
