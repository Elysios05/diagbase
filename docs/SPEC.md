# DiagBase — Spécification

> **Moteur d'extraction fiable de documents normés** : des PDF, des scans ou des documents Word deviennent des
> données validées par IA, avec contrôle qualité, revue humaine qui *apprend*, et questions en langage
> naturel traduites en SQL sécurisé. Domaine phare : les **diagnostics immobiliers** (DPE, amiante, plomb,
> électricité, gaz, termites, ERP, Carrez). Domaines vitrines : factures fournisseurs, baux de location,
> contrôles techniques automobiles.

## 1. Problème et périmètre

Agences, notaires, syndics et bailleurs reçoivent des milliers de rapports de diagnostic en PDF,
de formats hétérogènes selon le diagnostiqueur. Répondre à « quels lots de cet immeuble ont un
DPE F ou G ? », « l'amiante a-t-elle déjà été repérée dans ce bâtiment ? », « quels diagnostics
expirent dans 3 mois ? » demande de rouvrir les PDF un par un. Le même problème se pose pour tout document
**normé** — dont la forme varie d'un émetteur à l'autre mais dont le contenu suit une règle : une facture,
un bail, un procès-verbal de contrôle technique.

**Objectif produit :** répondre en 30 secondes à « ce bien a-t-il déjà été diagnostiqué pour X,
avec quel résultat, et est-ce encore valide ? », et aux questions équivalentes des autres domaines
(« quelles factures de ce fournisseur ont un total incohérent ? », « quels baux expirent cette année ? »,
« quels véhicules doivent repasser en contre-visite ? »).

**Principe directeur :** la donnée est réglementaire. La **fiabilité prime sur la vitesse** :
l'IA ne doit jamais inventer ni déduire un résultat absent du document. Un écart écrit dans le document
(total faux, verdict contraire aux défaillances) est signalé et part en revue, jamais corrigé.

### Domaines

Ce qui fait la valeur du projet ne dépend pas du domaine : machine à états, reprises, OCR, découpage, localisation
des valeurs, score pondéré, revue qui apprend, garde-fou SQL. Un **domaine** n'apporte que des données (types,
champs, libellés, motifs de détection) et quelques fonctions courtes (règles de cohérence, versement, lecteur
mock), réunies dans un dossier `diagbase/domaines/<code>/` et déclarées dans un registre écrit à la main.
Conception, contrat et décisions : [domaines.md](domaines.md).

| Domaine (`code`) | Types | Rôle |
|---|---|---|
| Diagnostics immobiliers (`immobilier`) | 8 : DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez | domaine phare, complet (liasses, fusions de doublons, administration des diagnostiqueurs) |
| Factures fournisseurs (`factures`) | facture, avoir | vitrine : totaux et lignes vérifiés, alias des raisons sociales |
| Baux de location (`baux`) | bail vide, bail meublé | vitrine : loyer et durée tels qu'écrits, fin de bail calculée, règles simplifiées |
| Contrôles techniques automobiles (`controle_technique`) | contrôle périodique, contre-visite | vitrine : verdict ↔ défaillances, kilométrage, validité par la règle écrite |

Les vitrines sont démontrables sans clé d'API (mode mock), avec 30 documents synthétiques chacune. Hors
périmètre : tout domaine industriel ou chimique, toute donnée réelle.

## 2. Modèle de données (PostgreSQL ; SQLite accepté en dev/tests)

Des **tables communes** à tous les domaines (`rapports`, `liasses`, `journal`, `alias`, `decisions_revue`,
`scores_historique`, `requetes`, `utilisateurs`…), puis des **tables propres à chaque domaine** avec **une vue
par domaine** que les questions interrogent. Des vues plutôt que des copies : une donnée se corrige à un seul
endroit. `rapports.domaine` dit à quel domaine appartient un document (choisi au dépôt, sinon déduit du type
détecté) ; la table `types_diagnostic` liste les types de tous les domaines, avec leur domaine.

| Domaine | Tables | Vue | Clé d'identité (anti-doublon au versement) |
|---|---|---|---|
| immobilier | `biens`, `diagnostiqueurs`, `diagnostics`, `points_controle`, `mesures`, `ref_biens`, `ref_diagnostiqueurs` | `v_diagnostics_complets` | (bien, type, date de visite, diagnostiqueur) |
| factures | `fournisseurs`, `ref_fournisseurs`, `factures`, `lignes_facture` | `v_factures` | (fournisseur, numéro) |
| baux | `bailleurs`, `ref_bailleurs`, `baux`, `locataires_bail` | `v_baux` | (bailleur, logement, date d'effet) |
| controle_technique | `vehicules`, `centres_controle`, `ref_centres_controle`, `controles_techniques`, `defaillances` | `v_controles_techniques` | (véhicule, type, date du contrôle) |

Le détail des vitrines est dans [domaines.md](domaines.md) §3.2. La suite de cette section décrit le domaine
phare : une table pivot `diagnostics`.

- `biens` (1 ligne / bien) : id, adresse normalisée, code postal, ville, type (appartement,
  maison, local…), année de construction, surface, lot, référence cadastrale, `cle_identite`
  (adresse normalisée + lot) pour le dédoublonnage.
- `diagnostiqueurs` : id, raison sociale, n° de certification, organisme certificateur.
- `rapports` : id, fichier source, empreinte SHA-256 (unicité), date de dépôt, statut (§4),
  compteurs de reprise, score qualité, JSON extrait, déposé par.
- `diagnostics` (pivot, 1 ligne / diagnostic) : id, rapport_id, bien_id, diagnostiqueur_id,
  type_diagnostic, date_visite, date_validite (calculée selon la règle du type), archetype,
  `resultat_binaire`, `valeur`, `unite`, `classe`, synthèse, niveau_confiance,
  extrait_justificatif (citation exacte du PDF), statut.
- `points_controle` (archétype composite) : diagnostic_id, code, libellé, résultat
  (conforme / anomalie / non vérifiable), commentaire, localisation.
- `mesures` (valeurs additionnelles nommées) : diagnostic_id, paramètre, valeur, unité,
  unité d'origine.
- `alias` : champ, valeur_variante, valeur_canonique, créé_par, créé_le, nb_utilisations.
- `journal` : horodatage, rapport_id, transition d'état, acteur, détail.
- **Clé d'identité d'un diagnostic** (anti-doublon au versement) : `(bien_id, type_diagnostic,
  date_visite, diagnostiqueur_id)`. Re-verser un rapport **met à jour**, ne duplique jamais.

### Trois archétypes de résultat

| Archétype | Exemples | Stockage |
|---|---|---|
| **Binaire** | amiante (présence / absence), termites | `resultat_binaire` |
| **Valeur** | DPE (classe énergie + GES, kWh/m²/an, kgCO₂/m²/an), plomb CREP (mg/cm²), surface Carrez | `valeur`/`unite`/`classe` + `mesures` |
| **Composite** | électricité, gaz (liste de points de contrôle avec anomalies) | `points_controle` ; verdict calculé : « sans anomalie » si aucun point en anomalie — **jamais saisi à la main** |

Un **référentiel des types de diagnostic** (table `types_diagnostic`) donne pour chacun :
archétype, champs attendus, règle de durée de validité, unité canonique. Le type détecté
**route** l'extraction (prompt et schéma spécifiques par type).

## 3. Extraction IA

- Prompt + **sortie structurée par schéma JSON** (Pydantic) propre à chaque type.
- Règles absolues : `null` si absent, ne jamais déduire un verdict non écrit, recopier les
  nombres à l'identique avec l'unité d'origine, vocabulaires imposés (sinon `AUTRE: …`),
  `niveau_confiance` + `extrait_justificatif` obligatoires, liste d'`alertes`.
- Fournisseur IA abstrait (litellm), modèle configurable par variable d'environnement,
  mode **mock** déterministe pour les tests et la démo sans clé.
- PDF scannés : OCR en repli (ocrmypdf/tesseract) si pas de texte.

## 4. Pipeline : machine à états

```
DISCOVERED → EXTRACTING → EXTRACTED → PARSED → VALIDATED → COMMITTED → ARCHIVED
                 ↘ (timeout) DISCOVERED
EXTRACTED → DISCOVERED            si structure invalide et retry_structure < 3
EXTRACTED → REVIEW_REQUIRED       si retry_structure = 3
PARSED    → VALIDATED             si score ≥ seuil (60) et 0 erreur bloquante
PARSED    → DISCOVERED            si score insuffisant et retry_donnees < 3
PARSED    → REVIEW_REQUIRED       si retry_donnees = 3
VALIDATED → ERROR                 échec technique au versement
REVIEW_REQUIRED → PARSED | DISCOVERED | REJECTED   (décision humaine)
```

- **Deux compteurs distincts** : `retry_structure` (JSON inexploitable → relancer a des chances
  de marcher) et `retry_donnees` (contenu incohérent → souvent le document ou la référence).
- Chaque étape est un worker idempotent qui ne traite qu'un état ; transitions journalisées.
- File de tâches (RQ/Redis, ou boucle de workers en base avec `SELECT … FOR UPDATE SKIP LOCKED`).
- Un watchdog remet en file les extractions bloquées au-delà d'un délai.
- Dépôt d'un fichier déjà connu : en revue → remplace et réinitialise ; en cours → refusé ;
  terminé → déduplication par empreinte.

## 5. Moteur qualité

Score 0–100 = somme pondérée de critères (**les poids totalisent 100**, vérifié au démarrage) :
présence des champs obligatoires du type, cohérence interne (classe DPE ↔ consommation, date de
validité ↔ date de visite, unités), concordance avec une **base de référence** (registre des
biens / diagnostiqueurs certifiés, fourni en CSV de démo), plausibilité des valeurs.
Pénalités intrinsèques (confiance basse, alertes). Erreurs bloquantes listées séparément.
Champs multi-valués : meilleur appariement. Historisation des scores pour détecter une dérive.

## 6. Revue humaine qui apprend (le cœur du projet)

Écran de revue : pour chaque champ en désaccord, valeur IA vs valeur de référence + extrait du
PDF. Quatre décisions :

| Décision | Ce rapport | Les suivants |
|---|---|---|
| Garder la référence + **créer un alias** | référence retenue | variante mémorisée, corrigée automatiquement |
| Garder la référence (erreur ponctuelle) | référence retenue | rien |
| Garder l'IA + **créer un alias** | IA retenue | la référence était mal écrite |
| Garder l'IA (cas isolé) | IA retenue | critère neutralisé pour ce rapport seul |

**Deux étapes** : (1) obligatoire — JSON corrigé réécrit, rapport → PARSED, décision journalisée,
en transaction ; (2) bonus — l'alias est appliqué à tous les rapports en revue concernés
(pré-filtre en SQL), re-notés ; l'utilisateur voit « N autres rapports corrigés grâce à votre
décision ». Si (2) échoue, (1) reste valide et l'utilisateur en est informé explicitement.
Verrou de revue (un rapport, un relecteur à la fois).

## 7. Questions en langage naturel → SQL sécurisé

- L'utilisateur pose sa question en français ; l'IA reçoit le schéma d'une **vue aplatie**
  (`v_diagnostics_complets`) + un **dictionnaire des valeurs réelles** (types, villes, classes).
- Garde-fou serveur : parse le SQL (sqlglot), **SELECT uniquement**, sur la vue autorisée
  uniquement, `LIMIT` imposé, exécution par un rôle PostgreSQL en lecture seule avec
  `statement_timeout`. Tout refus est expliqué.
- L'IA reformule ce qu'elle a compris ; le résultat indique sa complétude (lignes ayant des
  champs vides) et permet un export CSV/XLSX.
- Mode expert : constructeur de filtres sans IA, même garde-fou.

## 8. Rôles (vérifiés côté serveur, jamais seulement côté UI)

Lecteur (consulter, interroger) · Relecteur (déposer, réviser, relancer, rejeter) ·
Administrateur (fusionner des entités, doublons, standardiser, configurer, journaux).
Un compte inconnu = Lecteur. Un test automatique vérifie que **chaque endpoint** déclare son rôle.

## 9. Exploitation

Tableau de bord (volumes par état, taux de validation auto, file de revue, coût IA estimé),
health check, auto-test, journal, sauvegarde, détection de doublons (avec mesure avant
correction), standardisation d'un champ, archivage.

## 10. Stack cible

Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, PostgreSQL 16 (SQLite pour tests), Pydantic v2,
litellm, pdfplumber/pypdfium2 (+ OCR), RQ/Redis ou workers en base, pytest (+ couverture),
ruff + mypy, front léger (HTMX + Jinja ou React/Vite), Docker Compose, GitHub Actions.
Données de démo **100 % synthétiques** générées par script (PDF de diagnostics fictifs de
plusieurs « diagnostiqueurs » aux mises en page différentes, avec erreurs volontaires pour
alimenter la revue).
