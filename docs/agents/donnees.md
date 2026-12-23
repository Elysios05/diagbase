# Équipe Données

**Mission** : modèle de données, migrations, référentiel des types, vue de requête, rôle en lecture seule,
générateur de données **100 % synthétiques**.
**Fichiers** : `diagbase/models.py`, `db.py`, `views.py`, `referentiel.py`, `demo_seed.py`, `diagbase/demo/`,
`alembic/`, `data/`, `scripts/generer_demo.py`. **Tests** : `tests/test_modele.py`, `tests/test_generateur.py`
(+ `tests/donnees/`). **Spec** : §2 et données de démo.
**Contrats dont tu es propriétaire** (changement = issue au chef) : `models.py`, `referentiel.py`.

Alexandre veut **maîtriser SQLAlchemy** : style SQLAlchemy 2 (`Mapped[...]`, `mapped_column`, `select()`),
relations explicites, migrations Alembic écrites et relues à la main, SQL brut seulement là où il est
indispensable (vue, rôle, `statement_timeout`).

## Où en est le code (reprise du 5 déc)
Fait : tables du §2, clé d'identité anti-doublon, référentiel avec ERP et Carrez, migrations 0001–0004
(montées/descendues sur PostgreSQL 16 et SQLite), vue `v_diagnostics_complets`, rôle `diagbase_lecture`,
générateur de 200 PDF fictifs (4 cabinets, scans, erreurs volontaires, vérité terrain). Détails :
`docs/ETAT.md`, `docs/architecture.md`.

## Prochaines tâches (à confirmer par le chef)
1. Relire le modèle avec les yeux d'Alexandre : là où le code n'est pas idiomatique SQLAlchemy 2, le simplifier
   (sans changer le schéma) ; proposer au chef une courte doc « comment lire le modèle ».
2. Termites dans les données de démo si absent ; documents Word (.docx) fictifs si l'Extraction les prend en
   charge (horizon, voir `docs/agents/chef.md`).
3. ~~Annulation d'une fusion de biens~~ : fait (issue #28, voir Journal).

## Questions à poser à Alexandre
Volume et variété de la démo ; durées de validité si un type est ajouté.

## Journal
- 5 déc : équipe créée à la reprise (structure du calendrier de l'Avent). Rien de commencé.
- 6 déc — issue #28 (`donnees/issue-28-annulation-fusion`) : historique et annulation des fusions.
  - Table `fusions` (modèle `Fusion`, migration `0005` écrite à la main, montée/descente testée sur SQLite ;
    test PostgreSQL prêt, sauté sans `DIAGBASE_TEST_PG_URL`). Colonnes : `entite` (`bien` | `diagnostiqueur`),
    `source_id`, `cible_id`, `acteur`, `fusionne_le`, `avant`/`apres` (JSON des lignes touchées : les deux
    entités, leurs diagnostics, points de contrôle et mesures), `annulee_le`, `annulee_par`.
  - Nouveau module `diagbase/fusions.py` (à ajouter aux fichiers de l'équipe Données dans `CLAUDE.md`).
    API publique pour l'équipe Interface :
    - `capturer_etat(session, entite, source_id, cible_id) -> dict` : à appeler **avant** la fusion ;
    - `enregistrer_fusion(session, entite, source_id, cible_id, avant, acteur) -> Fusion` : **juste après** ;
    - `annuler_fusion(session, fusion_id: int, acteur: str) -> Fusion` : remet les lignes exactement comme
      avant (mêmes id, dates, `maj_le`), journalise `annulation_fusion` ; lève `FusionNonAnnulable`
      (sous-classe de `ValueError`, à traduire en HTTP 409) si fusion inconnue, déjà annulée, si une fusion
      plus récente touche les mêmes entités (« annule d'abord n° … ») ou si les données ont changé depuis ;
    - `lister_fusions(session, limite=100) -> list[Fusion]` : plus récentes d'abord.
    L'appelant fait `commit()` (ou `rollback()` après une erreur).
  - Choix technique : annulation refusée dès que les lignes ont changé depuis la fusion (aucune perte de
    données possible). Question posée à Alexandre sur l'issue #28 (refuser / annulation partielle).
  - Reste : l'équipe Interface branche `capturer_etat`/`enregistrer_fusion` dans `ops.merge_biens` et le
    bouton « Annuler » (issue #50). PR #49 ouverte.
- 6 déc — issue #29 (`donnees/issue-29-guide-modele`) : relecture du modèle et guide.
  - `docs/modele.md` (nouveau, à approuver par le chef en fusionnant) : lecture de `Mapped[...]`, relations,
    schéma Mermaid, rôle de chaque table, 7 requêtes `select()` réelles, ajouter une colonne (migration).
  - Code : seule simplification utile, l'import de `UTC` remonté en tête de `models.py`. Le reste du modèle est
    déjà du SQLAlchemy 2 idiomatique (`Mapped`/`mapped_column`, `select()`). Aucun changement de schéma, aucune
    migration.
  - Pour l'Interface (hors de mes fichiers) : `ops.py` (détection de doublons de biens) lit `len(b.diagnostics)`
    pour chaque bien (une requête par bien) ; un `selectinload` ou un `count` groupé serait plus rapide.
  - Reste : rien côté Données.
- 6 déc — issues #31 et #54 (`donnees/issue-31-docx-demo`) : Word et doublons dans la démo.
  - `diagbase/demo/docx_render.py` (nouveau) : un rapport est rendu en PDF par la mise en page de son cabinet,
    puis sa couche texte est réécrite en .docx (en-tête, pied, tableaux, lignes à tabulation) ; octets
    reproductibles (dates fixées). Même vérité terrain que le PDF ; les scannés ne deviennent jamais Word.
  - `generate()` / `ground_truth()` / `plan_documents()` : `docx_ratio` (défaut 0 : comportement inchangé pour
    benchmark et audits) et `n_doublons` (0 ; `None` = auto : 0 sous 30 rapports, puis 1 + n//60, max 4). La
    démo (`demo_seed`, `scripts/generer_demo.py --word 0.15 --doublons N`) les active : 15 % de Word par défaut.
    Les .docx sont dans le même dossier `pdf/` ; la vérité terrain a `fichier` en `.docx` et `adresse_variante`.
  - Doublons : un rapport « jumeau » (autre type de diagnostic) est rattaché au bien d'un autre rapport mais
    imprime l'adresse autrement (article omis, lettre doublée ou perdue, « 12bis ») avec similarité >= 0.9 ;
    de préférence chez un cabinet qui n'écrit pas la référence cadastrale (champ manquant d'un côté). Paires
    choisies sans faute de référence, pour qu'elles finissent toutes deux validées. `diagbase demo --n 80` :
    2 groupes ; `--n 200` : 4 groupes.
  - Tirages faits après le reste, dans un flux aléatoire à part : le plan existant ne bouge pas.
  - Pour le chef (hors de mes fichiers) : `benchmark.py` (`run_pipeline`, glob `*.pdf`) et
    `extraction/verdicts.py` n'activent pas encore le Word ; à brancher pour mesurer les .docx.
  - Précision (seed 42, n=200, extraction mock) : .docx 114 verdicts exacts sur 114, champs 856/856 ;
    PDF texte 482/482, champs 4114/4114 ; PDF scannés 94/95 (1 absent), champs 98,4 %.

- **Issue #30 : sauvegarde, restauration, purge du journal** (`diagbase/sauvegarde.py`, commandes ajoutées à `cli.py`).
  - `diagbase sauvegarde [--dossier D]` : SQLite = copie cohérente (API `backup` de sqlite3, sûre pendant que l'appli tourne) ;
    PostgreSQL = `pg_dump` (format custom), message clair si l'outil manque. Défaut : `<data_dir>/sauvegardes/`.
    Les PDF déposés (`data_dir/rapports`) ne sont pas inclus : à copier à part.
  - Restauration : arrêter l'appli, `diagbase restauration <fichier> --oui` (SQLite : copie ; PostgreSQL : `pg_restore --clean`).
    Sans `--oui`, la commande explique et ne fait rien.
  - `diagbase purge-journal [--jours N] [--simulation]` : **désactivée par défaut** (`DIAGBASE_JOURNAL_RETENTION_DAYS=0`).
    Jamais purgés : table `fusions`, événements `reclassement` et `annulation_fusion`.
  - **En attente d'Alexandre** : durée de conservation (options 1 an / 3 ans / aucune posées sur #30, recommandation 1 an).
  - `cli.py` (dossier du chef) : seulement 3 sous-commandes ajoutées, à relire.

- 6 déc — issue #77 (`donnees/issue-77-diagnostiqueurs-doublons`) : doublons de diagnostiqueurs.
  - Nouveau module `diagbase/doublons_diagnostiqueurs.py`. Règle (décidée par Alexandre via le chef) : doublon probable =
    raison sociale normalisée (casse, accents, ponctuation ignorés) **et** organisme certificateur identiques ; si l'un des
    deux manque, pas de doublon probable. Le numéro de certification n'est pas comparé.
  - API publique pour l'équipe Interface (session de l'appelant, il commit) :
    - `detecter_doublons(session) -> list[GroupeDoublons]` (`cle`, `membres`, `cible_suggeree_id` = celui qui a le plus de diagnostics) ;
    - `apercu_fusion(session, source_id, cible_id) -> ApercuFusion` : ne change rien (diagnostics déplacés / fusionnés, champs
      complétés, avertissements, `doublon_probable`) ;
    - `fusionner_diagnostiqueurs(session, source_id, cible_id, acteur, confirme=False) -> dict` : lève `FusionNonConfirmee`
      (`ValueError`) sans `confirme=True` ; renvoie `deplaces`, `fusionnes`, `fusion_id`. Enregistrée dans `fusions`
      (entité `"diagnostiqueur"`), annulable avec `fusions.annuler_fusion`.
  - Fusion : diagnostics déplacés vers la cible ; même (bien, type, date de visite) des deux côtés = on garde le rapport le plus
    récent ; champs vides de la cible complétés (organisme, nom de l'opérateur) ; source supprimée.
  - Fusion permise même si l'aperçu dit « pas un doublon probable » (avertissement affiché) : l'administrateur décide.
  - Démo : `ajouter_doublons_diagnostiqueurs` (appelée par `seed_demo`) crée 3 jumeaux (nom en majuscules, numéro `<n>-B`,
    reprend le dernier diagnostic). Idempotente.
  - Limite connue : si un futur rapport porte le numéro de certification de la source supprimée, le pipeline recréera un
    diagnostiqueur. Pas de table d'alias pour l'instant (à proposer si besoin).


- 10 déc — issue #102 (`donnees/issue-102-modele-liasses-positions`) : modèle des liasses et des positions.
  - Contrat validé par le chef sur l'issue. Migration `0008_liasses_positions` (réversible, testée SQLite et
    PostgreSQL 16) : table `liasses` (`Liasse` : fichier, chemin, empreinte unique, `nb_pages`, dépôt) ;
    `Rapport.positions` (JSON, `None` pour un Word ou avant extraction ; forme dans `docs/modele.md`) ;
    `Rapport.liasse_id` (FK nullable indexée) + `pages_liasse_debut` / `pages_liasse_fin` (1-based, inclus).
    Relations `Liasse.rapports` / `Rapport.liasse`.
  - Piège SQLite : ajouter une FK reconstruit `rapports`, ce qui casse la vue `v_diagnostics_complets` ; la
    migration la supprime puis la recrée (version 3, inchangée) et redonne le droit au rôle lecture seule.
    Noté dans `docs/modele.md` §7.
  - Générateur : `generate(..., n_liasses=0)` et `scripts/generer_demo.py --liasses N` (module
    `diagbase/demo/liasses.py`). Liasse = 2 à 5 diagnostics différents d'un même bien, même cabinet, même
    visite, sans erreur volontaire ni scan ; ouverture tour à tour aucune / page de garde / garde + sommaire.
    Fichiers dans `<out>/liasses/liasse_NNNN.pdf`, vérité terrain à part dans `<out>/verite_liasses.json`
    (`nb_pages`, `page_de_garde`, `sommaire`, et par diagnostic `type_diagnostic`, `page_debut`, `page_fin`,
    `attendu`, `canonique`) pour ne pas toucher `verite_terrain.json` ni le benchmark. Flux aléatoire à part :
    les rapports ordinaires ne changent pas. Octets reproductibles (date et /ID de PDFium fixés).
  - Reste : `demo_seed` / `diagbase demo` n'ingèrent pas encore les liasses (attend le découpage #106 et le
    pipeline #107).

- 11 déc — issue #130 (`donnees/issue-130-passages-plein-texte`) : passages et recherche plein texte.
  - Décision d'Alexandre (via le chef, sur l'issue) : table `passages` + index plein texte, base du futur
    assistant (#133, équipe Questions).
  - Migration `0009_passages` (réversible, testée SQLite et PostgreSQL 16) : `passages` (`Passage` : `rapport_id`
    FK `ON DELETE CASCADE`, `page`, `rang` sur la page, `texte` ≤ 500 car., `zones` JSON même forme que
    `Rapport.positions`, `None` pour un Word). Index créé par `views.create_fulltext` (aussi après `create_all`
    via un événement du modèle) : PostgreSQL = configuration `diagbase_fr` (french + unaccent), colonne générée
    `recherche tsvector` + GIN ; SQLite = FTS5 `passages_fts` + 3 déclencheurs. Le rôle lecture seule n'a aucun
    droit dessus (testé).
  - Module `diagbase/passages.py` (à ajouter aux fichiers Données dans `CLAUDE.md`). API stable pour Questions :
    `rechercher_passages(session, texte, limite=10, filtres: FiltresPassages | None = None, *, role: Role)
    -> list[PassageTrouve]` ; `FiltresPassages(rapport_ids, types_diagnostic, bien_id)` ; `PassageTrouve` :
    `passage_id, rapport_id, fichier_source, type_diagnostic, page, rang, texte, zones, pertinence, extrait`
    (extrait HTML échappé, mots trouvés en `<mark>`). Tous les mots requis ; limite bornée 1–100 ; question vide
    → `[]` ; rôle inconnu → `PermissionError` (tout rôle connu voit tout : un lecteur ouvre déjà chaque document).
  - Découpage : lignes formées dans l'ordre de lecture (un mot qui revient à gauche ou s'écarte de 0,7 hauteur
    ouvre une ligne : tient les scans de travers), paragraphe coupé par un saut vertical, ligne avec un écart
    > 15 pt = ligne de tableau seule. Page sans mots (Word, OCR sans boîtes) : texte `[page n]`.
  - Remplissage : `workers.extract_one` (autorisé par le chef) relit le document via le cache de l'extraction
    hors transaction, puis `indexer_rapport` remplace les passages (relance = recalcul ; illisible = aucun).
    Commande `diagbase passages [--reconstruire] [--chercher TEXTE]` (3 lignes dans `cli.py`).
  - SQLite n'a pas de racines françaises : préfixe approché (« isolés » → `isol*`) + quelques mots vides.
  - Mesures (démo 200 rapports = 219 documents, 2 264 passages, 10 questions × 20) : SQLite médiane 1,6 ms,
    p95 5,9 ms ; PostgreSQL 16 médiane 4,2 ms, p95 8,6 ms. `--reconstruire` : 1,2 s (cache de texte chaud).
  - Reste : l'assistant (#133) et l'écran (Interface) ; `docs/choix-techniques.md` pourrait citer le compromis
    SQLite/PostgreSQL (chef).

- 11 déc — issue #131 (`donnees/issue-131-historique-valeurs`) : historique des valeurs corrigées.
  - Décision d'Alexandre (via le chef, sur l'issue) : garder l'historique de chaque valeur corrigée.
  - Migration `0010_historique_valeurs` (réversible, testée SQLite et PostgreSQL 16) : table `historique_valeurs`
    (`HistoriqueValeur` : `rapport_id` FK `ON DELETE CASCADE`, `champ` = chemin texte comme les clés de
    `positions`, `ancienne_valeur` / `nouvelle_valeur` JSON, `source`, `utilisateur_id` FK nullable, `motif`,
    `cree_le`). Enum `SourceChangement` (`revue`, `alias`, `fusion`, `relance`, `admin`). Ajout seulement :
    l'ORM refuse modification et suppression (événements `before_update` / `before_delete`). Table du cœur
    (générique). Rôle lecture seule : aucun droit (testé sur PostgreSQL).
  - Module `diagbase/historique.py` (à ajouter aux fichiers Données dans `CLAUDE.md`) : `noter_changement`
    (une valeur ; rien si inchangée ; login → `utilisateur_id`, vide si automatique ou inconnu),
    `noter_differences` (deux extractions entières, feuille par feuille ; `apres=None` = effacement),
    `noter_changement_entite` (valeur d'un bien / diagnostiqueur → tous ses rapports), `chemins`,
    `lister_historique`.
  - Branché (autorisation écrite du chef sur #131) : revue (`apply_decisions`, `relancer`, propagation
    d'alias `_reapply`), pipeline (`parse_one` : alias à l'analyse + nouvel essai automatique ; relance
    après erreur ; reclassement → `admin` ; redépôt → `relance`), `fusions.py` (`enregistrer_fusion` et
    `annuler_fusion`, donc fusions de biens **et** de diagnostiqueurs, chemin `<entité>.<colonne>`).
  - Choix technique : une relance efface les valeurs (lignes « valeur → vide ») ; la nouvelle extraction qui
    suit n'est pas un changement (première lecture). Un nouvel essai automatique compare à l'essai précédent ;
    un alias qui redonne la valeur précédente ne laisse aucune ligne (pas d'aller-retour).
  - API : `GET /api/rapports/{id}/historique` (lecteur) → `ChangementValeur` (`champ`, `champ_libelle`,
    valeurs, `source`, `utilisateur` = login, `motif`, `cree_le`). Types web non régénérés (l'écran est une
    issue Interface).
  - Reste : `ops.standardise` (fichier Interface) modifie aussi des valeurs ; l'appel à
    `noter_changement_entite` y reste à brancher (#154). PR #155 ouverte.
- 17 déc : **P1-2 (#139), livrée en partie** (branche `donnees/issue-139-p1-2-types`).
  - Fait : `domaines/immobilier/reference.py` charge pour de bon les CSV de référence (`load` → nombre de
    lignes par table, `is_loaded` = au moins un bien de référence, comme `diagbase demo`) ; `bootstrap.py`
    (mandat du chef) passe par le registre (`sync_referentiel` parcourt `all_types()`, `load_reference`
    appelle `reference.load` de chaque domaine et garde son retour `(biens, diagnostiqueurs)`) ;
    `immobilier/types.py` définit lui-même `LISTS`, `VERDICTS`, libellés courts et `CHAMP_DATE` (plus
    d'import de `heuristique`, un test vérifie l'égalité avec la copie du lecteur mock) ;
    `diagbase/demo/__init__.py` importe le générateur à la première utilisation.
  - **Bloqué** : déplacer l'énumération, `TYPES` et les seuils dans `immobilier/types.py` avec ré-export
    par `referentiel`. Importer n'importe quel module de `diagbase.domaines` exécute le registre, qui
    importe les services enveloppés en P1-1 (`extraction.schemas`, `heuristique`, `prompts`,
    `pipeline.versement`…), qui ont eux-mêmes besoin de `TypeDiagnostic` au chargement : cycle. Essai fait
    (ré-export paresseux PEP 562) : 53 modules sur 120 ne s'importent plus en premier. Options soumises au
    chef sur #139.
  - Vérifié : empreintes identiques, benchmark `--n 200 --seed 42 --liasses 10 --scans-abimes 20` identique
    (hors date et durée), tests PostgreSQL 16 locaux (7) verts, chaque module s'importe seul.
- 17 déc : **P1-6a (#141)** (branche `donnees/issue-141-p1-6a-vue`).
  - `domaines/immobilier/vue.py` : `ViewSpec` au-dessus de `views.py`, qui reste figé (rien retiré ni changé
    pour les migrations 0001, 0002, 0004, 0008) ; un test vérifie nom, colonnes, version et SQL des versions
    1 à 3 dans les deux dialectes.
  - `views.create_readonly_role(conn, password, timeout_ms=5000, views=None)` : `GRANT SELECT` sur chaque vue
    de la liste ; `None` = `registered_views(conn)` = vues du registre **qui existent dans la base** (choix
    technique : les migrations fusionnées appellent sans liste ; à leur révision, la vue d'une vitrine
    ajoutée plus tard n'existe pas encore). Registre importé dans la fonction (cycle `models` → `views`).
    Nom de vue contrôlé (`[a-z_][a-z0-9_]*`) avant tout SQL. Pour l'immobilier, mêmes `GRANT` qu'avant
    (test PostgreSQL qui capture les requêtes).
  - Pour les vitrines (phase 2) : leur migration appelle `create_readonly_role` sans liste (toutes les vues
    présentes) — un appel avec une liste partielle retire les autres droits (`REVOKE ALL` d'abord).
  - Vérifié : empreintes identiques, tests PostgreSQL 16 locaux (8) verts, chaque module s'importe seul.
- 18 déc : **P1-6b (#145)** (branche `donnees/issue-145-p1-6b-demo`).
  - `domaines/immobilier/demo/` : `generator.py` (référentiel fictif, cabinets, résultats, erreurs, vérité,
    plan, doublons, `generate`), `layouts.py` (4 mises en page, `TITRES`), `liasses.py` (plan et rendu des
    liasses) ; code déplacé tel quel. `DEMO = DemoSpec(generate=...)` pointe sur ce générateur.
  - `diagbase/demo/` garde le générique : `pdf.py` (formatage FR, pied de page, `_build`), `assemblage.py`
    (pages simples, concaténation, octets reproductibles), `resultat.py` (`GenerationResult`,
    `compute_stats`, `DEFAULT_DOCX_RATIO`, `default_duplicate_count`), `scan.py`, `docx_render.py`, `domaine.py`.
    Aucun n'importe un domaine (test). `generator.py`, `layouts.py`, `liasses.py` ne font plus que ré-exporter
    (à retirer en P1-10).
  - Choix technique : l'orchestration (`generate`, `plan_documents`, doublons) reste dans le domaine, car elle
    manipule les objets immobiliers ; on en sortira une partie générique quand une vitrine en aura besoin.
  - Par le registre : `demo_seed` et `scripts/generer_demo.py` appellent `get_domain("immobilier").demo.generate` ;
    `diagbase init` (fichier du chef, minimum demandé par l'issue) teste `reference.is_loaded` de chaque domaine
    au lieu de `RefBien`.
  - Vérifié : démo `--n 200 --seed 42 --liasses 10` identique octet pour octet (215 fichiers), empreintes
    identiques, chaque module s'importe seul, benchmark identique à `main` sur la même machine (seules
    différences avec `docs/resultats.md` committé : durée et « bruit » 17 au lieu de 13 verdicts en revue, que
    `main` donne aussi ici : tesseract de la machine).
- 19 déc : **P2-0a (#183), socle des vitrines** (branche `donnees/issue-183-p2-0a-socle`).
  - Migration `0011_domaine` (réversible, `batch_alter_table` comme 0008, vue v3 et rôle recréés) :
    `rapports.domaine` (`String(32)`, nullable, index `ix_rapports_domaine`, lignes existantes →
    `immobilier`) et `types_diagnostic.domaine` (non nulle, `server_default` `immobilier`). Modèles à jour.
    Testée en montée / descente sous SQLite et PostgreSQL 16 local ; test « une seule tête Alembic ».
  - Rôle lecture seule sur plusieurs vues : rien à changer depuis P1-6a ; test PostgreSQL avec un second
    domaine factice (`v_exemple`) : les deux vues sont lisibles, pas les tables ; une liste partielle retire
    les autres droits.
  - `extraction/champs.py` (mandat du chef) : `CommonExtraction` (synthèse, confiance, extrait justificatif,
    alertes), `COMMON_FIELDS`, `TYPE_KEY = "type_diagnostic"`. Test : tout schéma du registre expose ces
    4 champs (mêmes types, contraintes, défauts) et `type_diagnostic: Literal[<code>]` ; l'immobilier garde
    `ExtractionBase`, qui y satisfait déjà.
  - `extraction/lecture_mock.py` (mandat du chef, ajout seulement) : lecteur générique de lignes codées —
    `read_coded_rows` (lignes `CODE | …`, colonnes par en-tête via `header_roles`, bordure droite ignorée),
    `unread_coded_rows` (lignes vues mais non lues, règles des scans), `split_unread_row`, `unread_alert`,
    `strip_leader_noise`, `clean_cell`, `is_row_like`, `is_coded_row`. Copie paramétrée du lecteur
    immobilier (motifs `table_start`, `not_a_row`, `continuation` en paramètres) ; **le lecteur immobilier
    n'est pas modifié**. Un test vérifie l'égalité exacte avec les fonctions immobilières sur le corpus OCR
    des tests et 24 documents à couche texte (graine 7). Choix : codes des vitrines = une lettre + deux
    chiffres (tolérés à l'OCR par `normalize_code`).
  - Non fait (hors fichiers Données) : `sync_referentiel` (`bootstrap.py`, chef) ne remplit pas encore
    `types_diagnostic.domaine` — le défaut suffit tant qu'il n'y a que l'immobilier ; à ajouter avec la
    première vitrine. Faire appeler le générique par le lecteur immobilier = tâche Extraction (facultatif).
  - Vérifié : empreintes identiques, benchmark identique à `main`, chaque module s'importe seul.
  - PR #188 ouverte (CI à vérifier, non fusionnée).
- 22 déc : **issue #132, contraintes de cohérence et index mesurés** (branche
  `donnees/issue-132-contraintes-index`). Décision d'Alexandre du 11 déc (sur l'issue).
  - Migration `0017_contraintes` (réversible, une seule tête) : 25 `CHECK` sur 16 tables des quatre
    domaines (liste dans `docs/modele.md` §7.1), seulement des règles que le code garantit ; listes de
    valeurs figées dans la migration, un test vérifie qu'elles égalent les `CheckConstraint` des modèles
    et les énumérations. Trois index sur `rapports` : `maj_le`, `(domaine, maj_le)`, `(domaine, statut)`.
  - Index : 184 requêtes réelles capturées par l'API (Suivi, détail, revue, tableau de bord, journal,
    doublons, exemples de questions des 4 domaines) sur PostgreSQL 16, démo `--domaine tous --n 1000
    --n-vitrine 100` (1 319 rapports) et copie ×10 ; `EXPLAIN ANALYZE` alterné avec / sans l'index (créé
    dans une transaction annulée), 20 tours. Suivi : 4,5 → 1,4 ms (×10 : 32,7 → 3,8) ; le reste inchangé.
    Écartés : deux index sur `journal`, un sur `scores_historique`, `(statut, domaine)`, rien pour les
    vues. Tableau et règle de choix dans `docs/choix-techniques.md`.
  - Sous SQLite, `batch_alter_table` reconstruit les tables : la migration coupe les clés étrangères
    (sinon `DROP TABLE rapports` échoue sur le journal, ou efface en cascade passages et historique),
    supprime puis recrée les 4 vues. Garde-fou : si une transaction d'écriture est ouverte (le PRAGMA est
    alors ignoré) et qu'une table parente a des lignes, erreur claire. Vérifié : démo SQLite et démo
    PostgreSQL (1 319 rapports) montées, descendues, remontées sans perte de ligne.
  - **En attente** (commentaire sur #132, recommandation A) : `rapports.score_qualite` 0–100 et
    `diagnostics.archetype` — des tests de l'Interface écrivent des valeurs hors règle (`+= 7` sur le
    score, `archetype="classe"`). Pas dans la PR ; une `0018` les ajoutera si le chef autorise la retouche
    des tests.
  - À proposer plus tard : retirer `ix_rapports_domaine`, devenu le début de deux index.
  - Vérifié : empreintes identiques, benchmark identique à `main`, `pytest -m postgres` (PostgreSQL 16
    local) vert.
- 23 déc : **issue #212, suite de #132** (branche `donnees/issue-212-contraintes-suite`). Décision du chef
  sur #132 : option A.
  - Migration `0018_contraintes_suite` (réversible, même traitement SQLite que 0017) :
    `ck_rapports_score_qualite` (0–100) et `ck_diagnostics_archetype` ; retrait de `ix_rapports_domaine`.
  - Mesure du retrait (PostgreSQL 16, démo de 1 319 rapports et copie ×10, 184 requêtes réelles,
    A/B alterné) : aucune requête ne l'utilisait, aucun plan ne change.
  - Tests : données seulement (mandat du chef) — `archetype="classe"` → `"valeur"` dans deux tests de
    l'Interface et trois des miens ; score corrompu de ±7 pour rester dans 0–100
    (`test_api_detail_revue.py`). Aucune assertion des autres équipes modifiée ; dans
    `test_socle_domaine.py` (à moi), l'index de `domaine` est vérifié comme première colonne d'un index.
  - `.gitignore` : les CSV des vitrines écrits par la démo dans `data/reference/`.
  - Vérifié : démo PostgreSQL et démo SQLite migrées / redescendues sans perte, empreintes identiques,
    benchmark identique à `docs/resultats.md`, `pytest -m postgres` vert. Suite : #134 (pgvector).
- 23 déc : **issue #134, recherche par le sens en option** (branche `donnees/issue-134-pgvector`).
  Décision d'Alexandre du 11 déc (sur l'issue).
  - Nouveau module `diagbase/vecteurs.py` (à ajouter aux fichiers Données dans `CLAUDE.md`) :
    réglage `DIAGBASE_EMBEDDINGS_MODEL` (lu par le module, pas dans `config.py`) ; modèles `mock`
    (déterministe, tests), `fastembed/<modèle>` (extra `.[vecteurs]`), sinon litellm (API, Ollama) ;
    colonne `passages.vecteur` hors ORM (pgvector `vector` sans dimension fixe ; SQLite : JSON) ;
    `enregistrer_vecteurs`, `rechercher_par_le_sens`, `fusionner_rrf` (k = 60),
    `completer_par_le_sens`.
  - Migration `0019_vecteurs` : sans effet si l'option est inactive ; DDL figé dans la migration.
    `passages.indexer_rapport` calcule les vecteurs, `reconstruire_passages` ajoute la colonne si besoin.
  - Point d'accroche dans l'assistant (équipe Questions, mandat du chef) : 6 lignes dans
    `RecherchePassagesBase.__call__` qui passent le classement plein texte à `completer_par_le_sens`.
  - Choix : **le sens ne répond jamais seul** (si les mots ne trouvent rien, rien n'est rendu : les
    questions sans réponse restent sans réponse). Question posée sur #1 ; décision du chef (23 déc) :
    option A, un seuil (B) pourra être rouvert après une mesure avec un vrai modèle.
  - pgvector installé sur le PostgreSQL 16 local (`postgresql-16-pgvector`) : test vert. Aucun modèle réel
    téléchargeable (huggingface.co refusé par le réseau de la session) : mesure faite avec le faux modèle
    seulement (`python -m tests.donnees.mesure_sens` : 10/10 au rang 1 avec ou sans sens, 2/2 sans réponse
    vides ; le jeu ne contient pas de reformulations).
  - Reste : mesure avec un vrai modèle ; image Docker `pgvector/pgvector:pg16` si l'option est activée
    (équipe Qualité) ; questions reformulées dans le jeu de l'assistant (équipe Questions).
