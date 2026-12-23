# Équipe Pipeline

**Mission** : machine à états, workers idempotents, reprises, watchdog, dépôt et déduplication.
**Fichiers** : `diagbase/pipeline/`. **Tests** : `tests/test_pipeline.py` (+ `tests/pipeline/`).
**Spec** : §4. **Contrat dont tu es propriétaire** (changement = issue au chef) : `pipeline/states.py`.

## Où en est le code (reprise du 5 déc)
Fait : machine à états de la spec, deux compteurs de reprise, watchdog, journal, dépôt par API et par dossier,
battement des workers. Détails : `docs/architecture.md`.

## Prochaines tâches (à confirmer par le chef)
1. Alertes : le battement des workers s'affiche mais n'alerte personne — proposer un mécanisme simple.
2. Traitement d'un **arriéré** (gros stock déposé d'un coup) : priorités, débit, reprise après arrêt
   (horizon, voir `docs/agents/chef.md`).
3. Reclassement d'un rapport mal typé (revenir à l'extraction avec un type forcé), journalisé.

## Questions à poser à Alexandre
Sortie de l'état `ERROR` ; canal d'alerte voulu.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 6 déc — issue #36 (gros arriéré), PR #55. Mesure : 1 000 PDF démo en 196 s (~307/min), arrêt brutal inclus. Nouveau module `diagbase/pipeline/arriere.py` :
  - **priorités** : un dépôt fait par une personne (page, API) passe avant l'arriéré des sources
    automatiques (`dossier-surveille`, `demo`, `benchmark`) ; 1/4 de chaque lot reste réservé à l'arriéré
    (jamais affamé). Pas de nouvelle colonne : on s'appuie sur `depose_par`.
  - **débit** : plafond optionnel d'extractions lancées par minute, paramètre `debit_extractions_minute`
    (table `parametres`, absent ou 0 = sans plafond), compté dans le journal (tient aux redémarrages et à
    plusieurs workers).
  - **progression** : `progression(session)` → nombres par état, terminés, en attente d'une personne,
    en file, débit récent, temps restant estimé. Pas encore affiché : issue #56 (interface).
  - **reprise** : rien de spécial à faire (une étape = une transaction, watchdog). Corrigé : un fichier du
    dossier surveillé déjà enregistré au moment d'un arrêt est rangé au redémarrage, plus « refusé ».
  - Tests : `tests/pipeline/` ; charge courte (20 PDF de la démo, arrêt brutal à mi-course puis reprise)
    par défaut ; grande version : `DIAGBASE_TEST_CHARGE=1000 pytest -m charge tests/pipeline`.
  - **À trancher par Alexandre** (commentaire sur l'issue #36) : règle de priorité, débit par défaut,
    délai de reprise après arrêt (watchdog 10 min). Défauts actuels = mes recommandations.
  - Prochaine étape : issue #35 (alerte quand un worker ne bat plus) ou #37 selon le chef.
- 6 déc — issue #51 (dépôt Word), option A retenue (recommandée dans l'issue). `diagbase/pipeline/depot.py` :
  - le format est reconnu **au contenu** : `%PDF-` → PDF ; zip contenant `word/document.xml` → .docx. Le nom
    du fichier ne compte pas (un .docx nommé `.pdf` est accepté et stocké `.docx`).
  - stockage `<empreinte>.pdf` ou `<empreinte>.docx` selon le contenu ; l'archivage garde le nom, donc l'extension.
  - dossier surveillé : `.pdf`, `.docx`, et `.doc` (ramassé seulement pour être refusé, motif écrit à côté
    dans `refuses/`). Les autres extensions restent ignorées.
  - messages de refus (français) : `.doc` → « format Word 97-2003 (.doc) non pris en charge : enregistrer le
    document en .docx » ; autre → « n'est ni un PDF ni un document Word (.docx) : formats acceptés : PDF, .docx ».
    Texte proposé, à valider par Alexandre si l'interface l'affiche telle quelle.
  - **pour l'Interface (issue #52)**, fonctions publiques : `detect_format(content: bytes) -> "pdf" | "docx" | None`,
    `refusal_reason(name: str, content: bytes) -> str | None`, constante `ACCEPTED_FORMATS` (`{"pdf": "PDF",
    "docx": "Word (.docx)"}`). Le type MIME d'un fichier stocké se déduit de l'extension de `chemin_stockage`.
    `deposit()` lève toujours `DepotRefuse` avec le motif.
  - Tests : `tests/pipeline/test_depot_word.py`.
- 6 déc — issue #37 (reclasser un rapport mal typé). Nouveau module `diagbase/pipeline/reclassement.py` :
  - `reclassify(session, rapport, nouveau_type, acteur, motif=None)` : renvoie le rapport à `DISCOVERED`
    (transition déjà permise, contrat inchangé) depuis **`REVIEW_REQUIRED` ou `ERROR` seulement**. Un rapport
    déjà versé (`COMMITTED`) n'est pas reclassable : les transitions l'interdisent, il se corrige par la revue.
    Sinon `ReclassementRefuse` (message français).
  - journalisé : événement `reclassement`, acteur, horodatage, détail JSON `{ancien_type, nouveau_type, motif}`.
    Rien n'est supprimé du journal ; les compteurs de reprise et la sortie IA précédente sont remis à zéro
    (elles concernent le mauvais type).
  - le type forcé n'a pas de colonne (ce serait `diagbase/db/`) : on le relit dans le journal
    (`forced_type(session, rapport_id)`, dernier reclassement). Limite : un nouveau dépôt du fichier ne l'annule pas.
  - le worker appelle `run_extraction(..., type_force=...)` seulement pour un rapport reclassé. **Ce paramètre
    n'existe pas encore** : issue #65 `[extraction]`. Route et bouton : issue #66 `[interface]`.
  - Prochaine étape : #35 ou #38 selon le chef.
- 6 déc — issue #35 (alerte worker silencieux). `diagbase/pipeline/alerte.py` : `silent_workers(session, now=utcnow,
  delay_minutes=None)` → liste d'`AlerteWorker` (worker, dernier_battement, silence_secondes, message français).
  - délai : paramètre `alerte_worker_delai_minutes` (table `parametres`), défaut 5 min (ma recommandation) ; valeur
    invalide ou ≤ 0 = défaut. Lit `worker_battement` et `worker_battement:<nom>` ; aucun battement du tout = une
    alerte « jamais vu ». Canal : tableau de bord seulement, aucun e-mail/réseau.
  - **À trancher par Alexandre** (commentaire sur #35) : délai 2/5/15 min, canal (tableau seul / + e-mail / + journal).
  - Affichage : issue `[interface]` ouverte (API du tableau + `Sante.tsx`). Tests : `tests/pipeline/test_alerte.py`.
- 6 déc — issue #38 (sortir un rapport de ERROR). Nouveau module `diagbase/pipeline/relance.py` :
  `restart_from_error(session, rapport, acteur, role, motif)` : renvoie un rapport `ERROR` en `DISCOVERED`.
  **Administrateur seulement** (contrôlé dans la fonction, en plus de la route), **motif obligatoire**, jamais
  automatique. Journal : événement `relance_manuelle`, acteur, horodatage, détail JSON `{motif, erreur_precedente}`.
  Compteurs de reprise et sortie IA précédente remis à zéro (`_reset`). Refus : `RelanceRefusee` (message français).
  - **Contrat : aucun changement nécessaire** — `ERROR → DISCOVERED` figurait déjà dans `states.TRANSITIONS`
    (l'issue le croyait absent). Test de contrat ajouté. Alternative laissée à Alexandre : statu quo (rapport
    corrigé = nouveau dépôt du fichier, qui remplace déjà un rapport `ERROR`).
  - Route et bouton : issue `[interface]` ouverte. Tests : `tests/pipeline/test_relance.py`.
- 10 déc — issue #107 (dépôt des liasses), décisions du chef dans l'issue. `diagbase/pipeline/depot.py` :
  - un PDF d'au moins 2 pages est lu **au dépôt** (couche texte seulement, pas d'OCR : une liasse scannée
    reste un seul rapport) puis passé à `decouper` ; 2 segments ou plus → une `Liasse` (empreinte du PDF
    entier, stocké une fois) + un `Rapport` par segment, avec son propre fichier (`extraire_pages`),
    `liasse_id`, `pages_liasse_debut/fin`, nom `<fichier> (p. a-b).pdf`. Journal : « découpé depuis la liasse
    n° X (« nom »), pages a–b, type « … » ». Ensuite pipeline normale. Word (.docx) jamais découpé.
  - doublon de liasse (même empreinte) : règles d'aujourd'hui appliquées à chacun de ses rapports
    (un rapport encore en cours → tout le fichier refusé ; en revue/rejeté/erreur → relancé ; versé → doublon).
    Un segment dont les octets sont déjà connus n'est pas recréé (règles d'un fichier connu, sans refus).
    Limite : `extraire_pages` n'est pas déterministe (octets différents à chaque appel), donc un même
    diagnostic dans deux liasses différentes donne deux rapports ; la dédup des diagnostics se fait au versement.
  - `DepotResultat` : + `rapports`, `nb_rapports`, `liasse` (action et `rapport` inchangés). Affichage :
    issue #114 `[interface]`. Dossier surveillé et API : même code.
  - `diagbase demo` dépose 5 liasses (`seed_demo(n_liasses=5)`, autorisé par le chef pour cet usage) ;
    l'image Docker pré-génère sans `--liasses` : rien n'y change tant que Qualité n'ajoute pas l'option.
  - Mesure : 20 liasses de démo → 20/20 découpées exactement, 69/69 segments aux bonnes pages ; après la
    pipeline 53 versés (type conforme), 16 en revue, tous pour le désaccord de raison sociale du
    diagnostiqueur avec la référence (alias de cabinet, attendu), aucun lié au découpage.
  - Tests : `tests/pipeline/test_depot_liasses.py`. PR à relire.
- 18 déc — issue #144 (P1-5, versement par le registre). Rangement sans changement de comportement :
  - le code du versement (`commit_extraction`, `upsert_bien`, `upsert_diagnostiqueur`, `VersementError`) est
    déplacé **tel quel** dans `diagbase/domaines/immobilier/versement.py` ; `pipeline/versement.py` les
    ré-exporte jusqu'à P1-10. Le domaine n'importe plus `pipeline.versement` (seulement des modules feuilles).
  - `CommitSpec.commit` renvoie désormais la **ligne du journal** de la transition COMMITTED (`str`), écrite par
    le domaine (« diagnostic n° 12 versé ») : le worker n'a plus à savoir ce qu'est un diagnostic. Ligne §2.2 de
    `docs/domaines.md` ajustée (seule retouche hors de mes fichiers, signalée dans la PR).
  - `workers.commit_one` aiguille par `domain_of_type(type_diagnostic).commit.commit(...)` ; la fonction
    `workers.commit_extraction` garde son nom (un test existant la remplace par monkeypatch).
  - `reclassify` valide le type par le registre (`domain_of_type`) au lieu de `TypeDiagnostic` : un type
    d'une future vitrine sera accepté sans retouche.
  - Vérifié : empreintes identiques ; benchmark identique à main sauf la durée du premier passage (temps
    machine, 108,7 s contre 67,3 s) ; tests SQLite et PostgreSQL verts. Tests :
    `tests/pipeline/test_versement_registre.py`. Prochaine étape : P1-10 (retrait des ré-exports) selon le chef.
- 20 déc — issue #184 (P2-0b, domaine facultatif au dépôt). Décisions techniques (pas de choix d'Alexandre
  attendu, sauf la question ci-dessous) :
  - `deposit(..., domaine=None)` : code validé par `check_domain` (registre ; sinon `DepotRefuse` « domaine
    inconnu : « x » (domaines connus : …) »). Choisi → `rapports.domaine` rempli tout de suite, ligne de
    journal « dépôt de « a.pdf », domaine « x » » (inchangée sans domaine) ; détection et découpage limités
    aux motifs **et** phrases exclues du domaine (`detect_code/code_scores/title_codes/decouper_pages(...,
    domaine)`, paramètre facultatif, API existante gardée). `Segment.code` ajouté (tout domaine) ;
    `Segment.type` reste le membre immobilier (None pour un type d'un autre domaine).
  - Chaque dépôt redit son choix : un fichier en revue redéposé prend le domaine du nouveau dépôt (None =
    détecté à nouveau).
  - Worker : `run_extraction(..., domaine=rapports.domaine)` quand il est connu (choisi, ou rempli par une
    extraction précédente : même résultat) ; `_fill_domain` le remplit à l'extraction et au parsing depuis le
    type détecté s'il est vide. `run_extraction` gagne `domaine=None` (Extraction, minimum signalé).
    `tests/factories.py::FakeExtraction` accepte `type_force`/`domaine` (ignorés) : fichier du chef, signalé.
  - Reclassement : `rapports.domaine` = domaine du nouveau type.
  - Dossier surveillé : `inbox/<domaine>/` (code du registre) dépose avec ce domaine, rangé dans son propre
    `traites/`/`refuses/` ; racine inchangée ; autre sous-dossier ignoré (journalisé une fois). Question
    posée sur #1 (ignorer / refuser les fichiers / créer les dossiers).
  - API : champ de formulaire `domaine` facultatif (400 si inconnu, avant lecture des fichiers), mandat du chef.
    Empreintes : seules `openapi / schéma Body_deposer_api_rapports_post` et `openapi / texte exact` changent.
  - Vérifié : benchmark `--n 200 --seed 42 --liasses 10 --scans-abimes 20` identique à main. Tests :
    `tests/pipeline/test_depot_domaine.py` (domaine fictif « essai » à deux types). PR à relire.
- 23 déc — issue #218 (refus métier au versement), branche `pipeline/issue-218-refus-metier`.
  `commit_one` : un `VersementError` (classe propre à chaque domaine, reconnue par son nom pour ne pas
  charger les domaines au démarrage du pipeline) → une ligne WARNING `commit refused for report N: raison`,
  sans trace ; toute autre exception → ERROR + trace comme avant. Comportement inchangé (rapport en ERROR,
  raison au journal du rapport). Tests caplog dans `tests/pipeline/test_versement_registre.py`.
