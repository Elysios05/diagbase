# Équipe Contrôle (moteur qualité + revue qui apprend)

**Mission** : noter chaque extraction contre la référence, et faire en sorte qu'**une correction répare tous
les rapports similaires**. C'est le cœur du projet.
**Fichiers** : `diagbase/quality/`, `diagbase/review/`, `normalisation.py`, `unites.py`.
**Tests** : `tests/test_qualite.py`, `tests/test_revue.py`, `tests/test_lecons.py` (+ `tests/controle/`).
**Spec** : §5, §6.

## Où en est le code (reprise du 5 déc)
Fait : score pondéré (poids = 100 vérifiés), alias transitifs sans cycle, unités canoniques, historisation,
qualité « fail-closed », revue en deux étapes avec propagation bornée et « N autres rapports corrigés »,
verrou de revue, triage par cause, validation forcée motivée. Benchmark : 52 interventions économisées sur 65.

## Prochaines tâches (à confirmer par le chef)
1. **Score explicable** : fournir, par rapport, le détail lisible de chaque critère (pour l'écran React).
2. Brouillon de revue et **priorité** dans la file de revue.
3. Alerte de **dérive** des scores (aujourd'hui affichée, sans alerte).
4. Standardisation au-delà des 4 champs actuels.

## Questions à poser à Alexandre
Aucune en attente. Tranchées : règle de priorité (impact puis ancienneté) ; seuil de dérive **−10 points** (6 déc).

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc (branche `controle/score-explique`) :
  - **Score expliqué** : `diagbase/quality/explication.py` — `expliquer_score(rapport)` /
    `expliquer_evaluation(dict)` lisent **l'évaluation enregistrée** (aucun ré-calcul du moteur) et rendent,
    par critère : poids, poids effectif (renormalisé si un critère est non applicable), points, points perdus,
    raison en français, champs en cause, contrôles (dont neutralisés) ; plus pénalités, erreurs bloquantes,
    synthèse et une ligne d'ajustement (arrondi ou plancher 0). Garantie testée :
    Σ points − Σ pénalités + ajustement = score enregistré ; sinon `EvaluationIncoherente` (jamais
    d'explication fausse). Le moteur note désormais `champs` sur chaque contrôle (rétrocompatible : les
    anciennes évaluations sans `champs` s'expliquent quand même, sans champs en cause).
  - **Priorité de la file** : `diagbase/review/priorite.py` — `file_de_revue(session, cle=cle_priorite)` ;
    règle recommandée (impact = taille du plus gros groupe de cause partagé, puis ancienneté en revue lue
    dans le journal, puis id). Question posée à Alexandre sur #1 ; **pas encore branchée** sur
    `next_report` ni sur l'API tant qu'il n'a pas tranché.
  - Route JSON du score expliqué demandée au chef (issue #5). PR #6.
  - Prochaine étape : selon la réponse d'Alexandre, brancher la priorité dans `next_report` ; puis alerte
    de dérive.
- 5 déc (lot 2, branche `controle/priorite-et-derive`) :
  - **Décision d'Alexandre** : file de revue triée par **impact puis ancienneté** (`cle_priorite`).
  - **Rapport suivant branché** sur la priorité : `diagbase/review/priorite.py` —
    `rapport_suivant(session, user, apres=None, cle=cle_priorite, now=None) -> int | None` ;
    `service.next_report(session, user, after_id=None) -> int | None` (signature inchangée) lui délègue.
    Saute les verrous actifs d'un collègue (verrou expiré = libre, son propre verrou gardé) ; avec
    `apres`, renvoie le suivant dans l'ordre de la file en bouclant ; si `apres` a quitté la file
    (décidé), renvoie le plus urgent ; ne renvoie jamais `apres` lui-même (`None` = rien d'autre).
  - **Fonctions publiques pour l'équipe Interface (signatures stables)** :
    `file_de_revue(session, cle=cle_priorite, now=None) -> list[EntreeFile]` (`EntreeFile.to_dict()` :
    `rapport_id, impact, en_revue_depuis, score, nb_erreurs_bloquantes, verrou_par`) et
    `next_report` / `rapport_suivant` ci-dessus. La route `GET /api/revue` trie encore par `maj_le` :
    à l'Interface de l'aligner sur `file_de_revue` (je ne touche pas `diagbase/api/`).
  - **Alerte de dérive** : `diagbase/quality/derive.py` — `detecter_derives(points, taille_fenetre=20,
    echantillon_min=10, seuil_points=10.0) -> list[AlerteDerive]` (pure, sans base ni horloge) et
    `points_depuis_base(session, depuis=None) -> list[PointScore]`. Groupes : par type de diagnostic et
    par cabinet (`diagnostiqueur.raison_sociale` extraite) ; fenêtre glissante en nombre de rapports
    (20 derniers vs 20 précédents, moitié/moitié pour un petit groupe, ≥ 10 par côté sinon silence) ;
    **premier score de chaque rapport seulement** (un re-score après correction masquerait la baisse).
    `AlerteDerive.message` : explication en français ; `to_dict()` pour l'API. Aucun envoi.
    L'indicateur global `ops.score_drift` (Interface) reste tel quel.
  - Seuil : options A (10 points, recommandée, appliquée), B (15 % relatif), C (statistique) posées
    sur #1. Prochaine étape : selon la réponse, ajuster `SEUIL_POINTS` ; exposer les alertes (Interface,
    via issue) ; puis brouillon de revue et standardisation au-delà des 4 champs.
- 6 déc (lot 3, branche `controle/libelles-lisibles`) :
  - **Seuil de dérive confirmé par Alexandre : −10 points** de moyenne (`SEUIL_POINTS = 10.0`, déjà en
    place, plus rien de provisoire) ; un test fixe la valeur par défaut.
  - **Libellés lisibles** : `diagbase/quality/libelles.py` — table `LIBELLES_CHAMPS` (tous les champs de
    l'extraction : « raison sociale du diagnostiqueur », « surface habitable »…), `libelle_champ(chemin)`
    (un chemin inconnu est rendu tel quel, jamais caché), `humaniser(texte)` (remplace les chemins dans un
    texte, idempotent, sert aux anciennes évaluations déjà enregistrées).
  - **Moteur** : les textes affichés utilisent les libellés (contrôles « … renseigné », « … conforme à la
    référence », « unité reconnue pour … », erreurs bloquantes dont « désaccord à arbitrer avec la
    référence : ville du bien »). Les `champs` / `champ` restent des **noms techniques**. Le calcul du
    score est inchangé (608 tests verts avant ajouts).
  - **Score expliqué** : textes humanisés (libellés de contrôles, détails, raisons, pénalités, erreurs
    bloquantes) ; champs techniques conservés (`champs`, `champs_en_cause`) avec, à côté, les champs
    `champs_libelles` / `champs_en_cause_libelles` (ajouts, rétrocompatibles) pour l'API et l'écran.
  - Test : aucun champ cité par le moteur (champs obligatoires, alias, chemins du code) ni du schéma
    d'extraction n'est sans libellé (`tests/controle/test_libelles.py`).
  - À savoir pour l'Interface : exposer `champs_en_cause_libelles` / `champs_libelles` dans l'écran ;
    `GET /api/revue` et les listes de désaccords gardent les chemins techniques.
- 6 déc (lot 4, branche `controle/verdict-illisible-en-revue`) :
  - **Décision d'Alexandre** (issue #15) : un **verdict illisible** sur un scan est une **erreur bloquante** ;
    le rapport part toujours en revue.
  - `diagbase/quality/verdicts.py` : lit les alertes `verdict illisible : <champ> (lu « … »)` de
    l'extraction (préfixe dupliqué, un test vérifie qu'il reste égal à
    `extraction.heuristique.UNREADABLE_VERDICT`). Un verdict bloque tant qu'il est **vide** et **non
    accepté** par un relecteur ; un chemin introuvable compte comme vide (fail-closed).
  - Moteur : une erreur bloquante par verdict, libellé de `libelles.py`
    (`LIBELLE_VERDICT_ILLISIBLE`) : « verdict illisible sur le scan, à lire sur le document : classe
    d'émissions de gaz à effet de serre (lu « Œ ») ». `libelle_champ` sait nommer les verdicts de liste
    (« résultat du point de contrôle E01 », « exposition au risque … », « résultat du matériau « … » »).
    Visible dans le score expliqué (erreurs bloquantes, synthèse).
  - Revue : une **correction manuelle** du verdict lève le blocage ; la **validation forcée motivée** reste
    possible : `force_validate` ajoute les champs illisibles aux neutralisations (le re-score n'en tient plus
    compte) et les cite dans le journal. Les autres erreurs techniques restent bloquantes.
  - Triage : nouvelle clé `verdicts_illisibles` (groupes par champ, sans clé d'élément de liste :
    `champ`, `motif`, `rapports`, `nb`) ; `autres_causes` exclut ces rapports. Pas de décision par lot
    (chaque verdict se lit sur son document). À l'Interface de l'exposer (`api/revue.py` `Triage`).
  - Marqueurs xfail des 2 tests #15 retirés dans `tests/extraction/test_verdicts.py` (autorisé par le chef).
  - **Saisie manuelle** : messages français (année, surface, entier) au lieu de « invalid literal for
    int() » ; plus de chemin technique dans le message. Le test Interface qui attendait l'ancien texte :
    autorisation demandée (issue #17).
  - Démo graine 42 (200 rapports) : **0** rapport envoyé en revue par cette règle (aucune alerte « verdict
    illisible » ; 95 verdicts lus sur les scans, 0 faux). Mais `rapport_0035.pdf` est versé avec un point
    de contrôle **G05 absent** (non lu, sans alerte) : cas de l'option 2 de #15, question posée à Alexandre.
  - PR #19 ouverte, #15 fermée. Question sur les points absents posée sur #1. Prochaine étape : selon #17,
    la ligne du test Interface ; selon #1, signaler les points de contrôle non lus.
- 6 déc (issue #39, branche `controle/issue-39-brouillon-revue`) :
  - **Brouillon de revue** : un relecteur interrompu retrouve ses décisions non envoyées. Un brouillon par
    (rapport, relecteur), privé (un collègue ne voit pas le tien), jamais appliqué tout seul.
  - Table `brouillons_revue` (`models.BrouillonRevue`, migration `0005`) : `id`, `rapport_id` (FK, index),
    `relecteur`, `decisions` (JSON), `maj_le` ; unicité (`rapport_id`, `relecteur`). Changement de
    `diagbase/models.py` à approuver par le chef en fusionnant.
  - **Fonctions publiques (Interface), `diagbase/review/brouillon.py`** :
    `enregistrer_brouillon(session, rapport_id, user, decisions: list[Decision]) -> Brouillon` (remplace ;
    liste vide = efface ; refus `RevueError` si rapport absent, pas en revue, champ vide/doublon, choix
    inconnu) ; `lire_brouillon(session, rapport_id, user) -> Brouillon | None` ;
    `effacer_brouillon(session, rapport_id, user) -> bool`. `Brouillon.to_dict()` : `rapport_id, relecteur,
    maj_le, decisions[{champ, choix, valeur_ia, valeur_reference, valeur_saisie}]`.
  - **Effacement automatique** (tous les relecteurs du rapport) : validation (`apply_decisions`, donc
    aussi les lots), `force_validate`, `rejeter`, `relancer`, sortie de revue par propagation d'alias.
  - Reste : l'Interface expose les routes et l'affichage (issue à ouvrir par le chef).
- 6 déc (issue #40, branche `controle/issue-40-standardisation`) :
  - **Règles de standardisation intégrées** (`normalisation.standardise_text`, appelée par
    `AliasIndex.canonical`, donc des deux côtés de la comparaison) : espaces normalisés (tous champs d'alias) ;
    `bien.ville` : `St`/`Ste` (mot entier) → `Saint`/`Sainte` ; `bien.reference_cadastrale` : « section +
    numéro » mis en forme `KB 0298` (jamais de fusion : `KB 0299`, `KC 0298` restent distinctes). Un alias
    appris par un humain prime après la règle. Rien d'autre n'est réécrit tout seul (cabinets, adresses :
    jugement humain, donc alias).
  - **Mesure (200 PDF, avant → après)** : graine 42 : rapports en revue 52 → 45, validés sans humain
    148 → 155, rapports ouverts par le relecteur 14 → 12, alias créés 10 → 8, exactitude `bien.ville` de la base
    99,5 % → 100 % ; graine 7 : 49 → 39, 151 → 161, 15 → 14, alias 4 → 2. Reste de la base identique (aucune
    régression). La ligne « interventions économisées par les alias » baisse (38 → 33, 34 → 25) : les règles
    en font désormais une partie, c'est le total d'interventions qui compte.
  - Liste admin `GET /api/admin/standardisation` : elle vient de `ops.STANDARDISABLE` (hors de mon dossier),
    inchangée. `ALIAS_FIELDS` est inchangé. Suggestion au chef : y ajouter `bien.reference_cadastrale`.
  - `docs/resultats.md` et le chiffre de `docs/choix-techniques.md` (13 / 52) sont à régénérer par le chef.
- 6 déc (issue #74, branche `controle/issue-74-garde-fou-cadastre`) :
  - **Question à Alexandre posée sur #74** (3 options : A refuser tout alias entre deux parcelles différentes ;
    B exiger une confirmation explicite avec motif ; C laisser tel quel). Recommandation : B.
  - **B implémentée en attendant** (réversible, une seule fonction à changer :
    `diagbase/review/garde_alias.py::verifier_alias_cadastre`). Concerne uniquement `bien.reference_cadastrale`
    quand variante et valeur canonique sont deux références bien formées (`MH 0019`) **et** différentes après
    standardisation (`kb0298` → `KB 0298` reste une simple variante). Une référence mal formée n'est pas gardée.
  - **Pour l'Interface** : `Decision` a un nouveau champ optionnel `confirmation_alias: str | None` (motif
    saisi par le relecteur ; vide = pas de confirmation). Sans motif, `apply_decisions` lève
    `review.service.AliasARevoir` (sous-classe de `RevueError`, donc 4xx déjà géré) avec `.code ==
    "alias_cadastre_a_confirmer"` et un message en français ; **rien n'est écrit** (ni alias, ni décision).
    L'écran doit alors proposer « Confirmer quand même » avec un champ motif obligatoire, puis renvoyer la
    même décision avec `confirmation_alias`. Le motif est inscrit au journal (`événement alias`, « confirmé,
    motif : … »). Le brouillon (#39) enregistre ce champ comme les autres.
  - Si Alexandre choisit A : faire lever sans condition dans `verifier_alias_cadastre` ; si C : retourner None.
- 10 déc (issue #104, branche `controle/issue-104-confiance-champ`, PR #110) :
  - **Confiance par champ** : `diagbase/quality/confiance.py` —
    `confiance_par_champ(session, rapport) -> dict[str, Confiance]` (`Confiance(niveau, raisons)`,
    `niveau` ∈ `sure` / `a_verifier` / `douteuse`, `to_dict()`), clé = chemin du champ au format de
    `Rapport.positions` (#102) : `bien.adresse`, `bien.surface` (une mesure = un champ),
    `resultat.points_controle[2].resultat` (indice à partir de 0). Helper public `champs_valeurs(payload)`.
  - **Règles retenues (décision technique, à reporter dans `docs/choix-techniques.md` par le chef)** ;
    le pire niveau l'emporte, toutes les raisons sont listées (raisons positives comprises) :
    - **douteuse** : valeur absente de `positions` (ou liste vide) ; contrôle de **cohérence** du moteur
      en échec sur ce champ (classe ↔ valeur, dates, unité…) ; contrôle de **plausibilité** en échec
      (ajouté par rapport à l'issue : une valeur hors bornes est aussi suspecte qu'une incohérence).
    - **à vérifier** : document lu par OCR (`ocr_utilise`, niveau rapport) ; valeur remplacée par un
      **alias appris** (sortie brute de l'IA ≠ valeur stockée, et l'alias explique l'écart ; une simple
      règle de standardisation ou une correction sans alias ne compte pas) ; contrôle de **concordance
      avec la référence** en échec (désaccord, inconnu du registre, certification expirée) ; valeur
      `AUTRE: …` hors vocabulaire ; `positions` à `None` (Word, ancien rapport : fail-closed) ; rapport
      pas encore noté.
    - **sûre** : retrouvée dans le document et rien de ce qui précède. Un champ que la référence ne
      couvre pas (ex. classe énergie) peut être sûr ; s'il est couvert, il doit concorder. Un écart
      **neutralisé par un relecteur** compte comme concordant (raison affichée).
    - Champ `null` / mesure sans valeur / chaîne vide : pas de niveau (absent du résultat).
  - Pas de stockage ; **aucune requête de référence** : on lit l'évaluation enregistrée (comme le score
    expliqué : le relecteur voit les mêmes faits que le score). Une seule requête (table `alias`), testée.
    Une ancienne évaluation sans `champs` n'accuse aucun champ.
  - En attendant #102, `positions` est lu par `getattr` et les tests posent l'attribut sur l'instance
    (objet factice de la forme de #102). À l'arrivée de #102 : lire `rapport.positions` directement et
    retirer le `type: ignore` du test.
  - Reste : route API + affichage (Interface) ; éventuellement l'OCR par page/zone si l'Extraction le
    fournit un jour dans `positions`.
- 18 déc (issue #143 P1-4a, branche `controle/issue-143-p1-4a-moteur`) :
  - **Moteur générique** : `quality/engine.py::evaluate` lit le domaine par `domain_of_type` et appelle
    `blockers` → `consistency` → `measures` (contrôle d'unité, générique) → `reference` → `plausibility`,
    dans l'ordre d'avant. Il garde les critères, poids, pénalités, l'arbitrage des champs d'identité
    (`quality.alias_fields`) et les verdicts illisibles (#15).
  - **Contrôles immobiliers** recopiés tels quels dans `domaines/immobilier/controle.py` (dont
    `best_ref_bien`, `BIEN_MATCH_MIN`, `SURFACE_TOLERANCE`, `_canon_value`). `Check`, `Critere`,
    `Desaccord` sont de vraies dataclasses dans `quality/domaine.py` ; `CheckContext` reste un `Protocol`
    (`session`, `aliases`, `compare`, `same_text`). `engine.py` ré-exporte les anciens noms jusqu'à P1-10.
  - **Contrat étendu** (issue #171 au chef, option A recommandée) : `consistency(ex, crit, blocages,
    today)` et `reference(ctx, crit, ex, blocages)` ; `ReferenceSpec.is_loaded` n'est pas utilisé car il
    ne regarde qu'une table sur deux.
  - Test du chef `test_moves_still_to_do_say_where_the_code_is` : retrait des 5 lignes du contrôle (même
    geste que P1-2), signalé dans la PR. Nouveaux tests : `tests/controle/test_moteur_domaine.py`.
  - Vérifié : empreintes identiques, benchmark identique à main, ruff/mypy/pytest/couverture verts.
  - Prochaine étape : P1-4b (#147) après fusion ; selon la réponse sur #171, adapter les signatures.
- 18 déc (issue #147 P1-4b, branche `controle/issue-147-p1-4b-revue`) :
  - **Revue par le domaine** : `review/service.py` lit `review_fields`, `alias_fields`, `numeric_fields`
    et `manual_entries` du domaine du type (`_qualities(type)`) ; type inconnu ou extraction absente →
    tous les domaines (aucun champ caché). `triage` prend les champs d'alias de tous les domaines.
    `REVIEW_FIELDS` / `NUMERIC_FIELDS` sont définis dans `immobilier/controle.py`, ré-exportés par le service.
  - **Saisies manuelles** : nouveau champ `QualitySpec.manual_entries` (surface en m², année de
    construction, mêmes messages) ; le contrôle « nombre entier » générique reste dans `_coerce`.
  - **Gardes d'alias** : la règle cadastrale (#74) est dans `immobilier/controle.py::garde_cadastre` ;
    `review/garde_alias.py::verifier_alias` trouve la garde du champ dans le registre
    (`verifier_alias_cadastre` = ancien nom). Exception générique `quality.domaine.AliasAConfirmer` ;
    `AliasARevoir(message, code)` reprend son code.
  - **Standardisation** : `normalisation.standardise_text` = espaces + règle du domaine
    (`standardise_ville`, `standardise_cadastre`, qui normalisent aussi les espaces).
  - **Unités** : tables dans `immobilier/controle.py::UNITS` ; `unites.all_units()` fusionne et refuse un
    conflit entre domaines ; `unites.UNITS` reste lisible (`__getattr__`) jusqu'à P1-10.
  - Contrat : issue #177 au chef (option A recommandée : garder `manual_entries` et `AliasAConfirmer`, §2.2).
  - Restent dans le cœur : `ALIAS_FIELDS` et `LIBELLES_CHAMPS` (proposé en chantier séparé) ;
    `api/exploitation.py` à brancher sur `verifier_alias` en P1-10.
  - Vérifié : empreintes identiques, benchmark identique à main (seules les durées diffèrent),
    ruff/mypy/pytest/couverture. Tests : `tests/controle/test_revue_domaine.py`.
- 23 déc (issue #219, branche `controle/issue-219-sans-reference`) :
  - **Décision d'Alexandre (option A, quatre domaines)** : registre vide = critère de concordance neutralisé
    (aucun contrôle ajouté, poids réparti), jamais bloquant, mention « Non vérifié contre un registre » ;
    référence apprise par la revue ; une référence chargée reste prioritaire.
  - **Moteur** : `CheckContext.non_verifie(entite)` ; `Evaluation.non_verifie` → clé `non_verifie_registre`
    seulement si non vide (évaluations avec référence identiques, empreintes des évaluations inchangées).
    `quality/domaine.py` : états `OFFICIEL` / `APPRIS` / `VIDE` (`etat_registre`, `lignes_registre`) et
    `RegistreSpec` (`QualitySpec.registres`). Les 4 `controle.py` : plus de blocage « base de référence vide » ;
    immobilier registre par registre (#171).
  - **Référence apprise** : `review/reference_apprise.py` (`apprendre`, `lister`, `corriger`, `retirer`,
    `exporter_csv`) ; appelée par `apply_decisions` si le rapport corrigé est valide (jamais par
    `force_validate`) ; `ResultatRevue.references_apprises`. Colonnes de provenance (mixin
    `models.ProvenanceReference`, migration `0022`), rechargement CSV qui garde les lignes apprises.
  - **Choix prudents** (docs/domaines.md §5) : rien appris dans un registre officiel ; registre appris seul :
    inconnu = non vérifié ; rien appris d'une validation forcée ni d'un rapport encore invalide.
  - Fichiers d'autres équipes touchés sur mandat du chef : Données (`models.py`, `modeles.py`,
    `reference.py`, migration), Interface (`api/references.py`, `api/rapports.py`, `api/revue.py`, web), Qualité
    (`benchmark.py`, `scripts/benchmark.py`, option `--sans-reference`, empreintes OpenAPI).
  - Prochaine étape : selon la relecture, faire trancher par Alexandre les choix prudents.
- 23 déc (issue #237, branche `controle/issue-237-lignes-liste`, option 1 décidée par le chef) :
  - **Chemins** : `quality/aliases.py` lit et écrit `resultat.<liste>[clé].champ` pour une ligne existante
    (`trouver_ligne`, `LigneIntrouvable`, message en français). Clé absente ou en double : refus, jamais de
    création ; `get_path` rend `None`, donc le blocage reste (y compris si une seule des deux lignes du même
    code est vide). `CLES_LISTES` y a déménagé, toujours lisible depuis `quality/verdicts.py`.
  - **Décision** : seule une saisie (`manuel`) tranche une ligne ; les autres choix sont refusés (pas d'alias,
    et « ia » ne lève pas le blocage sans valeur). Trace par clé (`…[D07].gravite`), libellé juste dans
    l'historique ; par rang si le nom du matériau dépasse la colonne (80 ou 200 caractères).
  - Valeur hors vocabulaire : message en français avec les valeurs possibles, pour tous les champs.
  - **Écran** (mandat Interface) : `review_screen` ajoute sous chaque liste les lignes à lire ; elles ont
    « Corriger », et « Reprendre » pour deux lectures. Lignes absentes ou en double : « Autres actions ».
  - Ni migration, ni dépendance, ni changement d'OpenAPI. Tests : `tests/controle/test_lignes_liste.py`.
  - À signaler : pour un champ simple, l'API accepte encore le choix « ia » sur un verdict vide, ce qui lève
    le blocage sans valeur ni motif (l'écran ne le propose pas). Non modifié, à arbitrer par le chef.
  - Prochaine étape : relecture du chef.
