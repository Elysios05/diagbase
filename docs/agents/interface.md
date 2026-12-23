# Équipe Interface (API + écrans)

**Mission** : l'API FastAPI, les rôles et comptes côté serveur, l'exploitation, et les écrans — à **réécrire en
React 19 + TypeScript (strict) + Vite** dans `web/` (décision d'Alexandre du 5 déc).
**Fichiers** : `diagbase/api/`, `web/` (React ; l'HTMX `diagbase/web/` est retiré depuis #26), `auth.py`, `security.py`,
`comptes.py`, `ops.py`. **Tests** : `tests/test_api.py`, `test_roles.py`, `test_comptes.py`,
`test_health.py` (+ `tests/interface/`, `web/src/**/*.test.tsx`). **Spec** : §8, §9.

Alexandre veut **maîtriser React + TypeScript** : composants courts, hooks standard, TanStack Query pour les
appels API, routeur simple, CSS simple ; pas de bibliothèque d'état globale tant qu'elle n'est pas nécessaire.
Toute nouvelle dépendance front se discute avec lui.

## Où en est le code (reprise du 5 déc)
API JSON (≈45 routes) et interface HTMX + Jinja (≈34 pages : dépôt, suivi, revue champ par champ, recherche,
administration, comptes), rôles vérifiés par un test par endpoint. Captures : `docs/captures/`.

## Prochaines tâches (à confirmer par le chef)
1. Squelette `web/` : Vite + React + TS strict, oxlint, Vitest, routeur, connexion, proxy vers l'API en dev,
   types générés depuis l'OpenAPI (`openapi-typescript`), build servi par FastAPI.
2. Réécrire les écrans un par un (connexion → suivi → dépôt → revue → questions → administration), en gardant
   l'HTMX jusqu'à ce que l'écran React équivalent soit fusionné ; ajouter les routes JSON manquantes.
3. Nouveautés d'usage : notification au relecteur qu'il a du travail, score expliqué à l'écran, annulation
   d'une fusion (avec Données/Contrôle).
4. Retirer `diagbase/web/` quand tout est remplacé (avec l'équipe Qualité pour l'e2e).

## Questions à poser à Alexandre
Réponses reçues le 5 déc : style « pétrole », ordre détail → revue → dépôt → questions → administration.
Réponses du 6 déc : après une décision on reste sur le rapport (message + « Rapport suivant ») ; actions
secondaires de la revue en React avant le dépôt ; confirmation simple avant « Relancer l'extraction ».

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc — tâche 1 (`interface/squelette-react`, PR #7) : `web/` créé (Vite 8, React 19, TS 5 strict,
  oxlint, Vitest 5 + Testing Library + jsdom, React Router 8, TanStack Query 5, openapi-typescript).
  TypeScript reste en 5.x : openapi-typescript 7 n'accepte pas TS 6/7. Écrans React : connexion et suivi
  par état (lecture seule, filtre dans l'URL `?statut=`, rafraîchi toutes les 5 s) ; le détail d'un
  rapport renvoie encore vers la page HTMX `/rapports/{id}`. Build servi sous `/app/` par
  `diagbase/api/spa.py` (route publique, repli sur `index.html`, dossier `DIAGBASE_WEB_DIST`).
  Session = cookie httpOnly posé par `/api/connexion` (aucun jeton stocké côté navigateur).
  Modèles Pydantic de réponse ajoutés (`Moi`, `Connecte`, `ListeRapports`, `RapportResume`) pour des
  types générés utiles ; JSON inchangé. Tests : `tests/interface/test_react.py`, `web/src/**/*.test.tsx`.
  Captures : `docs/captures/react/` (script `web/scripts/captures.py`, Chrome système ici).
  Style provisoire = palette « pétrole » de l'HTMX ; 3 directions proposées sur l'issue #1 (en attente).
  Prochaine étape : selon la réponse d'Alexandre (style, ordre des écrans), écran détail d'un rapport
  puis dépôt. À signaler à Qualité : l'image Docker doit construire `web/dist` (étape Node).
- 5 déc — lot 2 (`interface/detail-et-revue`) : décisions d'Alexandre appliquées (style pétrole, détail
  puis revue). API : `GET /api/rapports/{id}/score` (Lecteur, 404/409, modèle `ScoreExplique`, issue #5) ;
  détail typé `RapportDetail` (bien d'après le document, diagnostics versés, extrait, journal avec états) ;
  `GET /api/revue` suit `review.priorite.file_de_revue` (rang, impact, en revue depuis, phrase `regle`) ;
  `/api/revue/suivant` appelle `review.service.next_report` (priorité branchée par Contrôle, PR #11 fusionnée) ;
  écran, verrou, décision typés. Écrans React : `/rapports/:id` (composant `ScoreExplique`), `/revue`,
  `/revue/:id` (verrou pris à l'ouverture, reprise journalisée, 4 décisions, message serveur
  « N autres rapports corrigés… » ou avertissement si la propagation échoue, bouton « Rapport suivant »).
  Le suivi ouvre le détail React. Lien « Revue » affiché aux relecteurs (le serveur vérifie toujours).
  Choix provisoires (question posée sur #1) : après une décision on reste sur l'écran avec le message et
  « Rapport suivant » (l'HTMX enchaîne directement) ; forcer / corriger à la main / relancer / rejeter /
  décision par lot renvoient vers l'ancien écran HTMX. Tests : `tests/interface/test_api_detail_revue.py`,
  `web/src/screens/{RapportPage,RevuePage}.test.tsx`. Captures : `docs/captures/react/` (detail, revue-*).
  Remarque pour Contrôle : les raisons et erreurs bloquantes du moteur citent le chemin brut du champ
  (`diagnostiqueur.raison_sociale`) ; un libellé serait plus lisible.
  Prochaine étape : selon la réponse d'Alexandre, actions secondaires de la revue en React, puis dépôt.
- 6 déc — lot 3 (`interface/revue-actions-secondaires`) : décisions d'Alexandre appliquées (on reste sur le
  rapport après une action ; actions secondaires avant le dépôt). API (`diagbase/api/revue.py`) : routes
  existantes typées (`forcer` → `ResultatRevue`, `relancer`/`rejeter` → `RapportResume`, `triage` →
  `Triage`/`GroupeCause`, `lot` → `ResultatLot`) ; `ChampExtrait.modifiable` (même règle que l'HTMX : ni
  type, ni mesures) ; la correction manuelle passe par `POST …/decisions` (choix `manuel`) et le serveur
  refuse un champ non modifiable ou une valeur vide ; `lot` refuse `manuel` ; motifs contrôlés dans la
  route (400 en français au lieu d'un 422). Rôle relecteur (admin inclus) sur tout, testé. Écran React :
  case « Corriger » dans « Tous les champs extraits », bloc « Autres actions » (forcer avec motif,
  rejeter avec motif, relancer, libérer), confirmation du navigateur avant forcer / rejeter / décision par
  cause, erreurs du serveur affichées, tout grisé sans le verrou ; section « Causes les plus fréquentes »
  dans la file. Plus aucun lien vers l'HTMX depuis la revue React. Main fusionnée (PR #13 Contrôle) :
  `ScoreExplique` affiche `champs_en_cause_libelles` (ajoutés au modèle de l'API). Correctif : sur écran
  moyen, un tableau large ne fait plus déborder la page (`minmax(0, 1fr)`). Tests :
  `tests/interface/test_api_revue_actions.py`, `web/src/screens/RevueActions.test.tsx`. Captures
  `revue-correction|actions|rejet|lot-*`.
  Question posée sur #1 : confirmation avant « Relancer l'extraction » (non, comme l'HTMX, pour l'instant).
  À signaler à Contrôle : une année saisie invalide renvoie « valeur invalide pour … : invalid literal for
  int() … » (texte Python en anglais, vient de `review/service.py`).
  Prochaine étape : écran de dépôt.
- 6 déc — lot 4 (`interface/depot-et-confirmation`) : décision d'Alexandre appliquée : confirmation du
  navigateur avant « Relancer l'extraction » (« L'extraction actuelle sera abandonnée. »), comme forcer et
  rejeter. API (`diagbase/api/rapports.py`) : `POST /api/rapports` typé (`ReponseDepot` / `ResultatDepot` :
  `fichier`, `action` cree|remplace|doublon|refuse, `rapport_id` ou null, `message` du serveur) ; un fichier
  trop gros est refusé avant d'être lu en mémoire (taille annoncée par le multipart) ; nouvelle route
  `GET /api/rapports/limites-depot` (relecteur : formats, `accept`, taille max en Mo, dossier surveillé).
  Écran React `/depot` (lien « Dépôt » pour les relecteurs) : glisser-déposer + « Choisir des fichiers »,
  liste à retirer avant envoi, envoi **un fichier par requête** (progression = lignes traitées, barre
  `<progress>`), résultat par fichier avec les libellés de l'HTMX (Déposé / Remplacé / Ignoré / Refusé),
  lien « Voir le rapport n° … » et « Suivre la file » ; erreurs HTTP sur la ligne du fichier ; un lecteur
  voit le refus du serveur. Le résultat s'affiche au-dessus du formulaire (visible sans défiler sur
  téléphone). Aucun contrôle de type/taille dans le navigateur (le serveur décide). HTMX `/depot` inchangé.
  Tests : `tests/interface/test_api_depot.py`, `web/src/screens/DepotPage.test.tsx`,
  `RevueActions.test.tsx` (confirmation). Captures `depot-choix|resultat-*`. Le script de captures
  demande une base neuve `diagbase demo --n 80` (l'étape « décision par cause » consomme les causes).
  Questions possibles pour Alexandre (non bloquantes, posées dans le rapport) : libellé « Ignoré » vs
  « Déjà connu » ; refuser dans le navigateur un fichier trop gros avant l'envoi.
  Prochaine étape : écran questions (ordre décidé).
- 6 déc — lot 5 (`interface/questions-et-finitions`, PR #20) : décisions d'Alexandre appliquées : dépôt, libellé
  **« Déjà connu »** (React et HTMX) ; un fichier de plus de `taille_max_mo` (50 Mo, lu sur
  `/api/rapports/limites-depot`) est **signalé** dès qu'il est choisi (badge sur la ligne + alerte), l'envoi
  reste possible et le serveur refuse. Triage : modèle `GroupeIllisible` + clé `verdicts_illisibles` dans
  `Triage` (`diagbase/api/revue.py`) ; la section « Causes les plus fréquentes » montre un bloc « Résultat
  illisible sur le scan, à lire sur le document » (champ, nombre, liens vers chaque rapport), **sans
  décision par lot**. Écran React **`/questions`** (lien « Interroger », tous les rôles) : question,
  reformulation, complétude (lignes avec champs vides, cellules vides marquées), tableau (200 lignes au
  plus, comme l'HTMX), SQL replié, refus expliqué (400 : motif + SQL proposé), autres écritures à cocher,
  valeurs proches si aucun résultat, export CSV/Excel (rejoue le SQL conservé via `requete_id`), mode expert
  (colonnes/opérateurs en français, valeurs suggérées par `<datalist>`, 6 filtres au plus), historique avec
  « Rejouer le même SQL ». API : routes `/api/requetes/*` typées (`ReponseRequete`, `RefusRequete` déclaré en
  400, `Historique`, `SchemaRequetes`), JSON inchangé, `diagbase/nlsql/` non modifié. Tests :
  `tests/interface/test_api_requetes.py`, `test_api_triage_illisibles.py`,
  `web/src/screens/QuestionsPage.test.tsx`, `DepotPage.test.tsx`, `RevueActions.test.tsx`. Captures
  `questions-*`, `depot-trop-gros-*` (le script en profite pour tout régénérer).
  Choix provisoires (questions posées dans le rapport) : en-têtes du tableau = nom de colonne mis en forme
  (« Date visite », « Annee construction » : sans accents) ; libellés des opérateurs du mode expert.
  Prochaine étape : écran d'administration (ordre décidé).
- 6 déc — issue #22 (`interface/issue-22-administration`) : écran React **`/admin`** (lien « Administration »
  pour les administrateurs ; un autre rôle voit « réservée aux administrateurs », le serveur refuse de toute
  façon). API (`diagbase/api/exploitation.py`) : routes d'administration typées, JSON inchangé (`Doublons`,
  `ResultatFusion`, `ResultatStandardisation`, `ListeAlias`, `Parametres`, `ListeUtilisateurs` + clé
  `roles`, `CompteRole`/`CompteActif`/`CompteStatut`, `Archivage`) ; nouvelles routes
  `GET /api/admin/biens/fusion-apercu` (aperçu sans rien changer, `ops.preview_merge_biens` : bien conservé
  avant/après, champs complétés, sort de chaque diagnostic déplacé/fusionné) et
  `GET /api/admin/standardisation` (champs standardisables). Toutes testées « admin seulement » (lecteur,
  relecteur, anonyme refusés). Écran : doublons (mesure avant correction, choix conserver/supprimer,
  « Voir l'aperçu », « Confirmer la fusion » + confirmation du navigateur, mesure avant → après),
  standardisation (Prévisualiser puis « Appliquer à N ligne(s) » confirmé), alias (suppression confirmée),
  comptes (rôle, désactiver confirmé, créer, réinitialiser ; refus du serveur affiché sur la ligne), seuil,
  archivage confirmé, lien de sauvegarde. Auto-test et journal laissés à l'écran tableau de bord (#23).
  Bouton « annuler une fusion » : PR suivante, après #28 (Données). Tests :
  `tests/interface/test_api_admin.py`, `web/src/screens/AdminPage.test.tsx`. Captures `admin-*` (le script
  demande deux groupes de doublons : la démo n'en contient aucun, ajoutés à la main pour les captures ;
  issue #54 ouverte pour Données). Correctif : la barre de navigation passe à la ligne sur téléphone.
  Question posée sur #22 : fusion des **diagnostiqueurs** (A : issue séparée, recommandé ; B : règle « même
  raison sociale et même organisme » ; C : choix libre dans une liste) + 3 choix provisoires de l'écran.
  PR #57 ouverte. Main fusionnée (#28 arrivé : `diagbase/fusions.py` pas encore branché sur `ops.merge_biens`). Prochaine étape : réponse d'Alexandre sur #22, bouton d'annulation (brancher `fusions.enregistrer_fusion` dans la fusion), puis #23.
- 6 déc — issues #23 et #56 (`interface/issue-23-tableau-de-bord`) : écran React **`/tableau-de-bord`**
  (lien « Tableau de bord » pour tous les rôles, en tête de la barre). API : nouveau module
  `diagbase/api/tableau.py` (les routes tableau de bord, auto-test et journal y sont déplacées depuis
  `exploitation.py`, typées, JSON inchangé + nouvelles clés) : `GET /api/tableau-de-bord` (lecteur) ajoute
  `alertes_derive` (`quality/derive.detecter_derives(points_depuis_base(...))`, seuil −10 points) et
  `seuil_derive_points` ; `GET /api/pipeline/progression` (lecteur, `pipeline/arriere.progression`, fenêtre
  5 min, + `debit_max`) ; `PUT /api/admin/debit` (admin, 0 = sans plafond, 0 à 10000 sinon 400 en français,
  journalisé « débit d'extractions : sans plafond → 30 par minute ») ; `debit_extractions_minute` ajouté à
  `GET /api/admin/parametres` ; `/api/health` typé (`Sante`). Écran : 4 indicateurs (comme l'HTMX),
  progression (barre, en file, attendent une personne, terminés, débit, temps restant, plafond ; relue toutes
  les 5 s), réglage du plafond (admin, dans le bloc progression), dérives (phrase du serveur + méthode),
  volumes par état (liens vers le suivi filtré), santé (health check + âge du battement **sans jugement** :
  l'alerte « worker silencieux » viendra du serveur avec #35, emplacement prévu dans `Sante.tsx`) ;
  auto-test (au bouton) et journal (30 dernières entrées) pour les admins. Tests :
  `tests/interface/test_api_tableau.py`, `web/src/screens/TableauPage.test.tsx`. Captures `tableau-*`
  (script `web/scripts/captures_tableau.py` ; données ajoutées à la main pour les captures : 24 rapports en
  file et un historique de scores en baisse). Questions posées sur #23 et #56 (textes, place du réglage,
  page d'accueil). Prochaine étape : réponses d'Alexandre, puis #35 côté affichage quand Pipeline l'aura livrée.
- 6 déc — issues #50 et #63 (`interface/issue-50-annulation-fusion`, une PR) : **historique et annulation
  des fusions**. `ops.fusionner_biens` (nouveau) = `fusions.capturer_etat` → `ops.merge_biens` (inchangé,
  sans historique) → `fusions.enregistrer_fusion`, même transaction ; appelé par l'API React et la page HTMX.
  Choix : enrober plutôt que modifier `merge_biens`, car le test de Données
  (`tests/donnees/test_fusions.py::fusionner`) enregistre lui-même l'historique autour de `merge_biens`
  (sinon double enregistrement et échec du test des fusions enchaînées). API : `ResultatFusion.fusion_id`,
  `GET /api/admin/fusions` (100 dernières, adresses lues dans la copie d'avant fusion),
  `POST /api/admin/fusions/{id}/annuler` (`FusionNonAnnulable` → 409, message du serveur tel quel ;
  rollback). Écran : sous-section « Historique des fusions » dans « Biens en double probable » (date, bien
  supprimé, bien conservé, par, « Annuler la fusion » + confirmation du navigateur, ou « Annulée le … par … »),
  message « Fusion annulée : … », refus affiché sur la ligne ; fusion et annulation relisent les deux listes
  (clés dans `components/admin/cles.ts`). Textes provisoires (pas de question posée : reprennent ceux de
  #22). #63 : `find_duplicate_biens` compte les diagnostics en une requête groupée (test qui compte les
  requêtes : constant, ≤ 2). Tests : `tests/interface/test_api_fusions.py`, `test_api_admin.py` (routes admin
  seulement), `AdminPage.test.tsx`. Captures `fusions-*` (script `web/scripts/captures_fusions.py`, démo
  fraîche, qui contient 3 groupes de doublons ; le refus est provoqué en modifiant le bien conservé dans la
  base). Reste : la page HTMX n'a pas de bouton d'annulation (remplacée par React) ; fusion des
  diagnostiqueurs toujours en attente de la réponse sur #22. PR #83 ouverte.
- 6 déc, issues #59 et #68 (`interface/issue-59-questions-completude`, une PR) : **détail de complétude** et
  **suggestions pendant la frappe**. API (`diagbase/api/requetes.py`) : `Completude.detail_colonnes`
  (`DetailColonne` : colonne, nb_vides, nb_lignes, pourcentage), clé obligatoire ; `GET /api/requetes/suggestions?q=`
  (Lecteur, `Suggestions`) appelle `suggerer(None, q, dictionnaire=…)`. Cache du dictionnaire : 60 s
  (`DICTIONNAIRE_TTL_S`), en mémoire du processus, rattaché au moteur de base (donc isolé entre tests ;
  `vider_cache_dictionnaire()`). Choix techniques : un alias validé par un administrateur apparaît dans les
  suggestions au plus 60 s plus tard. Écran : liste repliable « Détail par colonne » sous le résumé (« Lot : vide
  sur 2 ligne(s) sur 6 (33,3 %) », rappel « calculé sur les lignes affichées » si `tronque`) ; composant
  `ChampQuestion` (anti-rebond 150 ms via `useTemporise`, rien sous 2 lettres, flèches / Entrée / Échap,
  souris ; Entrée garde son sens habituel tant qu'on n'est pas entré dans la liste), règles oxlint
  `prefer-tag-over-role` désactivées pour ce seul fichier (motif ARIA combobox). Tests :
  `tests/interface/test_api_requetes.py`, `web/src/screens/QuestionsPage.test.tsx`. Captures `suggestions-*`,
  `completude-detail-*` (script `web/scripts/captures_suggestions.py`). Aucune question à Alexandre.
- 6 déc — issues #76, #75 et #73 (`interface/issue-76-accueil-reglages`, une PR). **Décisions d'Alexandre
  (#76)** : le tableau de bord est la **page d'accueil** (`/` → `/tableau-de-bord`, lien « DiagBase » vers
  `/`, après connexion → accueil) ; le réglage du plafond de débit va dans **Administration → Réglages**
  (la progression garde l'affichage seul). #75 : `GET /api/tableau-de-bord` ajoute `alertes_workers`
  (`pipeline/alerte.silent_workers`, phrases du serveur telles quelles) et `alerte_worker_delai_minutes` ;
  `Sante.tsx` les affiche au-dessus du battement (badge « Worker silencieux »), avec le seuil en aide.
  Délai réglable : `PUT /api/admin/alerte-worker` (admin, 1 à 1440, sinon 400 en français, journalisé
  « délai d'alerte worker silencieux : 5 → 15 minutes »), lu dans `GET /api/admin/parametres`. Réglages :
  composant `ReglageEntier` (plafond et délai, un bouton chacun). #73 : `bien.reference_cadastrale` dans
  `ops.STANDARDISABLE` ; **choix provisoire** : la standardisation applique la même garde que la revue
  (#74, `review/garde_alias.verifier_alias_cadastre`) : deux références bien formées différentes → 409,
  champ « Motif de la confirmation (journalisé) » puis renvoi avec `motif_confirmation` ; la page HTMX
  refuse simplement. Tests : `tests/interface/test_api_reglages.py`, `AdminPage.test.tsx`,
  `TableauPage.test.tsx`, `ConnexionPage.test.tsx` ; e2e : URL après connexion = `/app/tableau-de-bord`.
  Captures `accueil-*`, `sante-alerte-*`, `reglages-*`, `cadastre-motif-*` (`web/scripts/captures_reglages.py`,
  battement ancien et référence `MH 0019` ajoutés à la main) ; `captures_tableau.py` adapté. Textes
  provisoires, question posée sur #1. Prochaine étape : réponses d'Alexandre (textes, délai de #35).
- 6 déc — issues #89 et #25 (`interface/issue-89-admin-diagnostiqueurs`). #89 : `diagbase/api/diagnostiqueurs.py`
  (admin) : `GET /api/admin/diagnostiqueurs/doublons`, `GET .../fusion-apercu`, `POST .../fusionner` (400 sans
  `confirme: true`, l'écran l'envoie après l'aperçu et la confirmation du navigateur). Annulation = l'endpoint
  générique `POST /api/admin/fusions/{id}/annuler` (409 en français). Écran : section « Diagnostiqueurs en double
  probable » (cible suggérée par le serveur, aperçu, avertissements, confirmation) ; l'historique des fusions
  (biens et diagnostiqueurs, colonne Type) devient sa propre section « Historique des fusions ». #25 : `GET
  /api/relecteur/attente` (relecteur/admin) = `en_revue`, `disponibles`, `verrouilles` (verrou actif d'un
  collègue ; le sien compte comme disponible) ; compteur « N à relire (M ouvert(s)) » dans l'en-tête, lien vers la
  revue, rafraîchi toutes les 15 s. Libellé « à relire » (et non « en revue ») pour ne pas doubler le lien « Revue »
  (tests e2e). Aucun canal externe : 3 options proposées sur #1. Tests : `tests/interface/test_api_diagnostiqueurs.py`,
  `AdminPage.test.tsx`, `CompteurRevue.test.tsx`. Captures `diagnostiqueurs-*`, `compteur-revue-*`
  (`web/scripts/captures_diagnostiqueurs.py`). Prochaine étape : réponse d'Alexandre sur le canal, textes provisoires.
- 6 déc — issues #87, #66 et #82 (`interface/issue-87-actions-rapport`, une PR) : **actions sur un rapport**.
  API (`diagbase/api/rapports.py`) : `POST /api/rapports/{id}/relance-erreur` (admin, `{motif}`) appelle
  `pipeline.relance.restart_from_error` (`RelanceRefusee` → 400, phrase du serveur telle quelle) ;
  `POST /api/rapports/{id}/reclasser` (relecteur, `{type_diagnostic, motif?}`) appelle
  `pipeline.reclassement.reclassify` (`ReclassementRefuse` → 400) ; **choix** : un rapport en revue dont un
  collègue tient le verrou → 409 « Rapport en cours de revue par … », et les brouillons de revue sont effacés
  (le rapport quitte la revue, comme pour « Relancer l'extraction ») ; `GET /api/rapports/types-diagnostic`
  (lecteur, code + libellé du référentiel). `EcranRevue.type` ajouté. #82 (`diagbase/api/revue.py`) :
  `DecisionIn.confirmation_alias` ; `AliasARevoir` → **409 avec `{detail, code}`**
  (`code = "alias_cadastre_a_confirmer"`, modèle `RefusAlias`) pour le distinguer du 409 de verrou.
  Écran : composant `ActionsRapport.tsx` (panneau « Actions sur le rapport » du détail : « Relancer le rapport
  en erreur » pour un admin sur ERROR, motif obligatoire ; « Reclasser (mauvais type de diagnostic) » pour
  relecteur/admin sur revue ou erreur, liste sans le type actuel, lue à l'ouverture, motif facultatif ;
  confirmation du navigateur ; refus du serveur tel quel) ; `Reclasser` réutilisé dans `ActionsRevue`
  (désactivé sans verrou). Journal du détail : « Relance manuelle : Erreur → Déposé » / « Reclassement : … »,
  détail JSON écrit en clair (types, motif, erreur précédente). Revue : sur le refus d'alias, champ « Motif de
  la confirmation (journalisé) » + « Confirmer quand même » qui renvoie la décision avec `confirmation_alias`
  sur les choix d'alias. Tests : `tests/interface/test_api_actions_rapport.py`,
  `web/src/screens/ActionsRapport.test.tsx`. Captures `actions-rapport-*`, `relance-journal-*`,
  `alias-cadastre-confirmation-*` (`web/scripts/captures_actions_rapport.py` ; un rapport mis en ERROR et un
  désaccord cadastral MH 0019 / SV 0306 ajoutés à la main). Textes provisoires, question posée sur #1.
- 6 déc — issue #26 (`interface/issue-26-retrait-htmx`) : **inventaire avant retrait de HTMX, arrêt**.
  Toutes les pages et actions de `diagbase/web/` ont un équivalent React + route JSON (tableau complet dans
  #94), **sauf « Mon compte »** (`GET/POST /compte`, changer son propre mot de passe) : la route
  `POST /api/moi/mot-de-passe` existe mais aucun écran React ne l'appelle. Issue #94 ouverte (3 options,
  recommandation : écran `/app/compte` ouvert depuis le nom dans le bandeau). Rien n'est retiré. Prochaine
  étape : livrer #94 (après réponse d'Alexandre), puis reprendre #26 (redirection `/` → `/app/`, suppression de
  `diagbase/web/`, de ses tests et du parcours e2e HTMX, nettoyage Jinja et docs).
- 6 déc — issue #94 (`interface/issue-94-mon-compte`) : **écran « Mon compte »** (décision du chef, option 1 :
  reprise à l'identique de la page HTMX). `/app/compte` (`screens/ComptePage.tsx`), ouvert en cliquant sur son
  nom dans l'en-tête (`Layout`, lien `.moi`) : identifiant, nom, rôle, formulaire actuel / nouveau / confirmation
  et même aide ; appelle `POST /api/moi/mot-de-passe` (`api.changerMotDePasse`, tous les rôles). La
  confirmation est vérifiée dans le navigateur (même phrase que l'HTMX), le refus du serveur est affiché tel quel
  (« mot de passe actuel incorrect »…) ; succès = « Mot de passe changé. » sur la même page, champs vidés,
  `/api/moi` relu. Visiteur non connecté : « Connectez-vous pour gérer votre compte. ». Repris aussi de
  l'HTMX : bandeau « Votre mot de passe est provisoire. Choisissez-en un nouveau avant de continuer. »
  (`mdp_a_changer`, absent sur « Mon compte »). Tests : `web/src/screens/ComptePage.test.tsx`,
  `tests/interface/test_api_compte.py` (les trois rôles, refus en français, anonyme 403, journal sans le mot
  de passe, provisoire levé). Captures `compte-*` (`web/scripts/captures_compte.py`). Prochaine étape : #26.
- 6 déc — issue #26 (`interface/issue-26-retrait-htmx`, après #94 fusionnée dans la branche) : **HTMX retiré**.
  Supprimés : `diagbase/web/` (pages, templates, statiques, gestionnaire d'erreurs HTML), `tests/test_web.py`,
  `test_pages_comptes` de `tests/test_comptes.py`, `tests/e2e/test_parcours.py` (autorisation écrite du chef) ;
  `tests/e2e/conftest.py` inchangé (rien de propre à l'HTMX). `/` redirige (307) vers `/app/` (`api/spa.py`,
  route publique) ; l'icône `favicon.svg` passe dans `web/public/`. `diagbase/main.py` n'enregistre plus
  l'HTMX. `pyproject.toml` : `jinja2` retiré des dépendances, `package-data` (templates/statiques) et l'exclusion
  de couverture `diagbase/web/*` retirés ; `python-multipart` gardé (dépôt de PDF par l'API). Docs mises à jour
  (CLAUDE.md, README, ETAT, guide développeur : construire `web/` avant d'ouvrir le site ; architecture ;
  web/README). Tests : `tests/interface/test_react.py` (racine → `/app/`, anciennes pages en 404). e2e React :
  vert (un échec isolé sur 5 passages, non reproduit). Reste : le champ `derive` de `GET /api/tableau-de-bord`
  (« gardé pour la page HTMX ») n'a plus d'utilisateur ; anciennes adresses (`/suivi`…) non redirigées ;
  brief Qualité qui parle encore des e2e HTMX.
- 6 déc — issue #27 (`interface/issue-27-visite-guidee`) : **visite guidée** (`web/src/visite/`). Boîte de dialogue
  à étapes, sans bibliothèque, par rôle (lecteur 5 étapes, relecteur 7, administrateur 9, bienvenue et fin
  comprises). Ouverte seule à la première connexion d'un compte sur un navigateur ; « déjà vue » dans
  `localStorage` (try/catch ; stockage bloqué = jamais d'ouverture seule). « Mon compte » : « Lancer la visite »
  + case d'ouverture automatique. Navigateur piloté (`navigator.webdriver`) = pas d'ouverture seule, donc e2e
  et captures intacts, `tests/e2e/` non touché. Clavier : Tab piégé, Échap ferme, focus rendu à la fermeture.
  **Textes provisoires** (`etapes.ts`), à valider par Alexandre. Tests : `web/src/visite/Visite.test.tsx`.
  Captures `visite-*` (`web/scripts/captures_visite.py`). Prochaine étape : retours d'Alexandre sur les textes.
- 9 déc — issues #24 et #52 + finitions (`interface/issue-24-finitions`, une PR ; décisions du chef du 9 déc).
  **#24** : libellé français écrit à la main pour chaque colonne de la vue (`diagbase/api/colonnes.py`,
  `LIBELLES_COLONNES` + repli lisible pour une colonne calculée, « nb_x » → « Nombre de x ») ;
  `GET /api/requetes/schema` donne `libelle` par colonne et `max_filtres = 6` ; chaque réponse donne
  `libelles` (colonnes, complétude, variantes) ; l'écran n'utilise plus que ces libellés (`colonneLabel`
  supprimé). Mode expert : opérateurs déjà en clair, 6 filtres au plus vérifiés aussi par le serveur
  (`/expert` et `/export` : 400 « 6 filtres au plus : … »). L'export CSV/XLSX garde les noms techniques
  (fichier de données). **#52** : `limites-depot` annonce « PDF, Word (.docx) » et l'`accept` des deux
  (tirés de `pipeline.depot.ACCEPTED_FORMATS`) ; `format: "pdf" | "docx"` dans `RapportResume` et
  `EcranRevue` (déduit de l'extension du fichier stocké, `api/documents.py`) ; `GET /{id}/document` sert le
  fichier avec son vrai type et un nom à la bonne extension (PDF en ligne, .docx en téléchargement) ;
  `/{id}/pdf` garde la même réponse (hors schéma) ; `/{id}/texte` typé (`TexteRapport`). Écran :
  `components/Document.tsx` (`LienDocument`, `ApercuDocument`, `TexteExtrait`) : pour un .docx, revue et
  détail montrent le texte extrait à la place du lecteur PDF + « Télécharger le document Word » (visible
  aussi sur téléphone, hauteur limitée). **Anciennes adresses HTMX** (`/connexion`, `/tableau-de-bord`,
  `/depot`, `/suivi`, `/rapports/{id}`, `/revue`, `/revue/suivant`, `/revue/{id}`, `/recherche` →
  `/app/questions`, `/admin`, `/compte`) : 302 vers `/app/…`, requête conservée (`api/spa.py`).
  **`derive`** retiré de `GET /api/tableau-de-bord` (écran React ne l'utilisait pas) et de `ops.dashboard` ;
  `ops.score_drift` gardé (testé par `tests/test_lecons.py`, dont **une ligne** a été ajustée : hors de nos
  fichiers, signalé dans la PR). « Relancer » confirmé (déjà en place). **Textes** : règle écrite dans
  `web/README.md` (section « Textes » : vouvoiement, majuscule au premier mot, pas de point final sur
  titres/boutons, « … », vocabulaire rapport/document/diagnostic/revue/relire/relecteur, score qualité,
  diagnostiqueur) et appliquée : « Relire ce rapport », « Envoyer des documents », « Extrait du
  document », « Diagnostiqueur : » (au lieu de « Cabinet »), visite guidée (PDF ou Word, score qualité,
  journal). Tests : `tests/interface/test_api_word.py`, `test_api_requetes.py` (libellés, 6 filtres),
  `test_react.py` (redirections), `web/src/components/Document.test.tsx`, `QuestionsPage.test.tsx`.
  Captures `questions-libelles-*`, `questions-expert-*`, `depot-word-*`, `rapport-word-*`, `revue-word-*`
  (`web/scripts/captures_finitions.py`). `tests/e2e/` non touché.
- 10 déc — issue #105 (`interface/issue-105-revue-zones`) : **page du PDF avec zones et confiance par champ**
  (décisions du chef dans #105), branchée sur les vraies données (#102 `Rapport.positions`, #103 positions
  remplies par le worker, #104 `quality.confiance.confiance_par_champ`). API : `diagbase/api/pages.py` (rendu
  `pypdfium2` + Pillow ; modèles `Zone` et `ConfianceChamp` = niveau, raisons, `libelle`, `valeur` lue par
  `confiance.champs_valeurs`) ; libellé d'un élément de liste par sa clé (`CLES_LISTES` : « Résultat du point de
  contrôle E03 ») sinon par son rang (indice à partir de 0 → « n° 1 ») ; `GET /api/rapports/{id}/pages/{n}?largeur=`
  (lecteur, PNG, largeur 200 à 2000, défaut 1000, `Cache-Control: private, max-age=86400` + ETag
  empreinte-page-largeur, 304 ; 404 en français pour un Word, une page absente, un fichier absent) ;
  `nb_pages`, `positions` (**null** = valeurs non localisées : Word ou rapport extrait avant #103, l'écran dit
  alors « emplacement dans le document non disponible » et jamais « non retrouvé ») et `confiances` ajoutés à
  `RapportDetail` et `EcranRevue`. Écran : `components/PageZones.tsx` (`ListeConfiance` triée douteuse → à
  vérifier → sûre, badge couleur + mot, raisons de Contrôle, « Non retrouvé dans le document » ; `PageDocument` :
  image, Précédente / Suivante, « Ouvrir le PDF dans un nouvel onglet », cadres en pourcentages de la page, zone
  amenée à l'écran par un ref callback stable ; `useZoneChoisie` remis à zéro sur un autre rapport ;
  `DocumentConfiance` pour le détail, panneau « Document »). Revue : page à gauche, liste au-dessus des
  décisions ; ≤ 1100 px : liste, page, décisions (la page n'est plus masquée sur téléphone). Word inchangé.
  **Décisions du chef (10 déc, même PR)** : à l'ouverture (revue et panneau Document du détail), le premier
  champ de la liste (le plus douteux) est choisi d'office, sa page affichée et sa zone encadrée (sans faire
  défiler l'écran : le défilement vers le cadre n'a lieu qu'après un clic) ; la liste n'ajoute plus « Non
  retrouvé dans le document » quand une raison de Contrôle dit déjà « introuvable dans le document » (la phrase
  reste sous la page, à la place du cadre). Tests : `tests/interface/test_api_pages.py`,
  `web/src/components/PageZones.test.tsx`, `Document.test.tsx` adapté (l'iframe PDF de la revue est remplacée
  par l'image ; aucun e2e ne la cherchait). Captures `zones-*` (`web/scripts/captures_zones.py`, démo fraîche,
  rien de factice ; `zones-revue-absent-*` n'est produite que si un champ du rapport capturé est introuvable,
  ce qui n'arrive pas dans la démo actuelle : le cas est couvert par Vitest). Prochaine étape : retours d'Alexandre / du chef sur la PR.
- 10 déc — issue #114 (`interface/issue-114-depot-liasses`) : décision du chef (option 1) appliquée. API
  (`diagbase/api/rapports.py`) : `ResultatDepot` gagne `nb_rapports`, `rapport_ids`, `rapports`
  (`RapportDepose` : id, type si connu, pages de la liasse) et `liasse_id` (null pour un fichier simple ; 0 /
  listes vides pour un refus) ; `RapportDetail.liasse` (`LiasseOrigine` : id, fichier, nb_pages, pages du
  rapport) ; nouvelle route `GET /api/rapports/{id}/liasse` (lecteur, PDF de la liasse entière ouvert dans le
  navigateur, 404 en français si le rapport n'en vient pas ou si le fichier manque). Écrans : dépôt → sous le
  message du serveur, « Découpé en N diagnostics : » puis un lien par rapport (« Rapport n° X », type si connu,
  « pages a–b ») ; un fichier simple garde « Voir le rapport n° … ». Détail → ligne « Extrait de la liasse
  « nom.pdf », pages a–b » + « Ouvrir la liasse entière (N pages) ». Suivi inchangé. Tests :
  `tests/interface/test_api_liasses.py`, `test_api_depot.py` adapté, `DepotPage.test.tsx`,
  `RapportPage.test.tsx`. Captures `depot-liasse-*`, `rapport-liasse-*` (`web/scripts/captures_liasses.py`).
  Décisions du chef (10 déc) : la liste est titrée « Rapports créés : » (évite de répéter le message du
  serveur) ; le type n'est pas affiché dès le dépôt (il apparaît à l'extraction, quelques secondes après) : pas
  d'issue. Prochaine étape : retours sur la PR.
- 11 déc — issue #129 (`interface/issue-129-aide-contextuelle`) : **aide contextuelle sur chaque écran**
  (décisions d'Alexandre dans #129, appliquées telles quelles). Bouton « ? » dans l'en-tête (toujours visible,
  téléphone compris ; `aria-expanded`, `aria-controls="aide-panneau"`), raccourci `?` hors champ de saisie.
  Panneau latéral non modal (`web/src/aide/Aide.tsx`) toujours présent dans la page (`hidden` quand fermé, donc
  rouvert au même endroit) : à droite (24rem, le cadre lui fait de la place) ; ≤ 900 px, en bas (55 vh, l'écran
  reste visible au-dessus). Focus sur le titre à l'ouverture, rendu au bouton à la fermeture ; Échap ferme (sauf
  si un composant a déjà utilisé la touche : `ChampQuestion` fait maintenant `preventDefault` sur Échap).
  Contenu : un fichier par écran dans `web/src/aide/` (`types.ts`, index par chemin de route `AIDES`,
  `aidePour(pathname)` avec `matchPath`) : titre, intro, étapes numérotées, « Ce que fait cet écran »,
  avertissement (rapport, dépôt, file de revue, revue, administration), FAQ dépliable (3 à 6). Mise en évidence :
  chaque étape est un bouton ; survol, focus ou toucher ajoute la classe `aide-surbrillance` (contour + pulsation,
  coupée par `prefers-reduced-motion`) sur l'élément `[data-aide="…"]` de l'écran, amené à l'écran
  (`scroll-margin-bottom` sur téléphone pour ne pas finir sous le panneau). Étape dont l'élément n'est pas affiché :
  phrase `siAbsente` ou « Cet élément n'est pas affiché pour le moment. » ; recalculée à chaque changement de la
  page (`useSyncExternalStore` + `MutationObserver` : la règle oxlint `set-state-in-effect` interdit le setState
  dans un effet). `App.tsx` exporte `ECRANS` (liste des routes) : un test échoue si un écran routé n'a pas d'aide ;
  route inconnue → « Aucune aide pour cet écran. ». Bas du panneau : « Cette aide ne répond pas à votre
  question ? » → « Consulter le guide utilisateur » (`LIEN_GUIDE`, à remplacer par l'assistant avec #133) ;
  nouvelle route publique `GET /api/aide/guide-utilisateur` (`diagbase/api/aide.py`, `docs/guide-utilisateur.md`
  en texte brut UTF-8, 404 en français s'il manque ; sous `/api` pour passer par le proxy de Vite en dev).
  Attributs `data-aide` ajoutés aux écrans (aucun changement visible ; l'export de `ResultatRequete` n'est plus
  rendu du tout sans `requete_id`). Visite guidée inchangée. Tests : `web/src/aide/Aide.test.tsx`,
  `tests/interface/test_api_aide.py`. Captures `aide-tableau|revue|questions-*`
  (`web/scripts/captures_aide.py`, démo fraîche `--n 80`). e2e inchangé et vert.
  Textes relus avec la visite et le guide (les raccourcis 1–4 / Ctrl+Entrée du guide n'existent pas en React :
  non mentionnés). Remarque pour le chef : `docs/guide-utilisateur.md` décrit encore ces raccourcis HTMX.
  PR #151 ouverte. Prochaine étape : retours sur la PR ; brancher l'assistant (#133) quand il arrive.
- 11 déc — issue #135 (`interface/issue-135-incoherences-guide`) : **incohérences relevées dans le guide**
  (décisions du chef dans #135, appliquées). 1) **Mot de passe provisoire imposé côté serveur** :
  `require_role(..., allow_provisional=False)` refuse (403, `auth.MDP_PROVISOIRE`) toute route non publique
  tant que `mdp_a_changer` ; seules `GET /api/moi` et `POST /api/moi/mot-de-passe` utilisent
  `lecteur_mdp_provisoire` (déconnexion publique). Test par route qui parcourt l'app
  (`tests/interface/test_api_mdp_provisoire.py` : toute nouvelle route est couverte d'office ; la liste des
  routes ouvertes est figée). Interface : `Layout` redirige vers `/compte` (plus de bandeau), liens relecteur
  masqués ; « Mon compte » affiche « Votre mot de passe est provisoire : choisissez-en un nouveau pour accéder
  à DiagBase. ». Comptes de démo non provisoires : e2e inchangé et vert. `tests/test_comptes.py` attendait
  l'ancien comportement (200 sur `/api/revue` avec un mot de passe provisoire) : adapté. 2) **Visiteur sans
  historique** (`diagbase/api/requetes.py`) : historique vide, rejeu et export par numéro refusés (403,
  `SANS_HISTORIQUE`), et la requête journalisée par `nlsql` est supprimée aussitôt (`_sans_historique`,
  `requete_id` null) — un paramètre `journaliser=False` dans `nlsql/service.py` serait plus propre (équipe
  Questions). L'export reste possible : il renvoie la question (+ variantes) ou les filtres
  (`api.exporter(DemandeExport)`). Panneau Historique d'un visiteur : « Connectez-vous pour garder
  l'historique de vos questions et les rejouer. ». `tests/test_nlsql_api.py` (2 tests vérifiaient la ligne
  « anonyme » du journal) et `tests/test_nlsql_complements.py` (2 tests de rejeu/export) : requêtes faites en
  connecté. 3) **Libellés d'états** : `pipeline/depot.py`
  `LIBELLES_STATUT` (mêmes libellés que `web/src/labels.ts`, test de concordance
  `tests/interface/test_libelles_statut.py`), messages de `depot.py` et `relance.py` (« seul un rapport en
  erreur peut être relancé (celui-ci est « Versé ») »), docstring de `depot.py` corrigée (REJECTED/ERROR
  remplacés et relancés) ; `tests/pipeline/test_relance.py` adapté. 4) `CausesFrequentes` : verdict simple →
  « Corriger » ; verdict de liste → relancer, forcer ou rejeter (aide de la file aussi). 5) Forcer : « Forcer
  accepte aussi les verdicts illisibles laissés vides : ils sont versés vides, et le journal le précise. ».
  6) Comptes : « Une personne connectée sans rôle attribué a les droits de lecture. ». 7) Suivi : « Les N
  derniers mis à jour sur M » quand la liste (300) est tronquée (total tiré des compteurs, sans changement
  d'API). Guide utilisateur mis à jour (provisoire, visiteur, historique, suivi, forcer). Captures
  `compte-provisoire-*`, `questions-visiteur-*`, `revue-forcer-*` (`web/scripts/captures_incoherences.py`).
  PR #157 ouverte. Prochaine étape : retours sur la PR.
- 11 déc — issues #156 et #154 (`interface/issue-156-ecran-assistant`) : **écran de l'assistant, page
  d'aide, historique des valeurs** (décisions du chef dans #156, appliquées). Assistant
  (`web/src/assistant/Assistant.tsx`) : page **`/assistant`** (menu principal, tous les rôles) et même composant
  **en bas du panneau « ? »** (remplace `LIEN_GUIDE`, supprimé ; pied du panneau limité à 55 % et défilant).
  Réponse : « J'ai cherché dans … (raison) », boutons Documents / Aide / Chiffres (route forcée, la même
  question est reposée et ajoutée à la conversation) ; sources = fichier · type · page, extrait surligné
  (positions en caractères Python → `Array.from`, jamais de HTML), lien vers la fiche / la revue / `/aide#…` ;
  réponse rédigée = phrases suivies de `[n]` cliquables (focus sur la source) ; Chiffres = `ResultatRequete`
  (`onVariantes` devenu facultatif : sinon une phrase renvoie à Questions) + « Ouvrir dans Questions »
  (`/questions?q=…&requete=…` : rejoue le même SQL, ou pose la question pour un visiteur). Conversation en
  mémoire du composant, « Effacer la conversation ». Entrée envoie, Maj+Entrée = nouvelle ligne.
  API : `SourceOut.fichier` / `type_diagnostic` (une requête pour toutes les sources) ; nouvelle route
  `GET /api/rapports/{id}/passages/{passage_id}` (lecteur, 404 « Ce passage n'existe plus… » si le passage
  appartient à un autre rapport ou a disparu à une nouvelle extraction) ; `GET /api/aide/images/{chemin}`
  (public, captures `docs/captures/` uniquement, chemin vérifié) pour les images du guide.
  Passage cité : `?page=&passage=` lu par `usePassageCite` (fiche et revue) : page demandée affichée, **aucun
  champ choisi par défaut**, zones du passage encadrées en pointillés (`zone-passage`, sans voile), texte
  cité au-dessus du document (Word compris), erreur du serveur + page demandée si le passage a disparu.
  Page **`/aide`** : `web/src/aide/markdown.tsx` (rendu maison : titres, paragraphes, listes avec lignes de
  suite, tableaux, code, citations, gras, italique, liens, images, `<kbd>`), sommaire des `##`, défilement
  vers l'ancre. Ancres identiques au serveur : cas partagés `web/src/aide/ancres-cas.json` vérifiés par
  pytest (`tests/interface/test_ancres_guide.py`) et Vitest. Historique : section « Historique des valeurs »
  de la fiche (`HistoriqueValeurs.tsx`, sources Revue / Alias / Fusion / Relance / Administrateur, auteur
  « automatique » si absent, vide → « Aucune valeur modifiée depuis l'extraction. »). #154 :
  `ops.standardise` appelle `historique.noter_changement_entite` (source admin, motif « standardisation :
  « X » → « Y » »). Guide utilisateur : sections Assistant et Historique des valeurs, « À venir » retiré.
  Empreintes qualité (#137) régénérées : seulement l'OpenAPI (2 routes, `PassageRapport`, `SourceOut`).
  Tests : `tests/interface/test_api_assistant_sources.py`, `test_standardisation_historique.py`,
  `test_api_aide.py` (images), `test_ancres_guide.py` ; Vitest `Assistant.test.tsx`, `markdown.test.tsx`,
  `AidePage.test.tsx`, `PassageHistorique.test.tsx` ; e2e `tests/e2e/test_parcours_assistant.py` (autorisé
  par le chef). Captures `assistant-*`, `aide-guide-*`, `rapport-historique-*`
  (`web/scripts/captures_assistant.py`). Choix provisoires (signalés dans la PR) : raison entre parenthèses,
  lien « Lire le guide utilisateur » sur la page Assistant, conversation aussi dans le panneau.
  Prochaine étape : retours sur la PR.
- **18 déc — #148 P1-8 (registre)** : rangement sans changement de comportement. Les libellés des colonnes
  de la vue vivent dans `domaines/immobilier/colonnes.py` (`COLUMN_LABELS`, déplacés tels quels) ;
  `api/colonnes.py` les ré-exporte (`LIBELLES_COLONNES`) jusqu'à P1-10 et `libelle_colonne` lit les
  `column_labels` du registre. `GET /api/rapports/types-diagnostic` lit `all_types()` ; `GET
  /api/requetes/schema` lit la vue du domaine `QUESTIONS_DOMAIN = "immobilier"` (seul domaine en phase 1) ;
  l'auto-test (`ops.selftest`) fait une ligne « Vue <nom> » par domaine et teste garde-fou et rôle lecture
  seule sur chaque vue. Registre lu dans les fonctions (`ops`, `libelle_colonne`). Docstring de la route des
  types gardée mot pour mot (elle est dans l'OpenAPI). Empreintes identiques, `web/src` inchangé après
  `gen:api`. Tests : `tests/interface/test_registre.py` (domaine fictif ajouté au registre le temps d'un
  test). Prochaine étape : retours sur la PR.
- **22 déc — #200 P3-1a (API par domaine)** : `GET /api/domaines` (lecteur, `api/domaines.py`) : domaines
  dans l'ordre du registre (immobilier d'abord), code, libellé, types (code, libellé, libellé court,
  archétype), `nb_rapports` et `compteurs` par état (zéros compris) ; `nb_rapports` total et `sans_domaine`
  (rapports dont le domaine n'est pas encore connu : déposés sans domaine et pas encore extraits, visibles
  seulement dans « Tous »). Filtre commun `FiltreDomaine` (`?domaine=`, vide = tous, code inconnu → 400
  « Domaine inconnu : « x » (domaines connus : …). ») sur `GET /api/rapports` (liste + compteurs),
  `/api/revue`, `/api/revue/triage`, `/api/revue/suivant`, `/api/tableau-de-bord`, `/api/requetes/schema`,
  `/api/requetes/suggestions` ; champ `domaine` facultatif dans `QuestionIn`, `ExpertIn`, `ExportIn`.
  Sans `domaine` : rien ne change (mêmes requêtes). `RapportResume.domaine` ajouté (hérité par la file de
  revue et le détail). Détail générique (`api/detail_generique.py`) : `RapportDetail.champs` (feuilles du
  schéma Pydantic du type, ordre du schéma, libellé `libelle_champ`, valeur, unité d'une `Mesure`, champs
  vides gardés) et `listes` (clé et verdict de `Domain.lists`, colonnes, lignes de cellules) ; champs communs
  et code du type exclus ; rien n'est calculé. Revue par domaine dans l'API (les services de Contrôle ne
  prennent pas de domaine) : file = même ordre restreint au domaine, rangs renumérotés ; triage = causes
  restreintes, `nb` et `verrouilles` recomptés ; suivant = même règle (verrou d'un collègue sauté, retour au
  début) dans le domaine. Tableau de bord (`ops.dashboard(session, domaine)`) : rapports, scores, alias (champs
  d'alias du domaine), dérives (types du domaine) filtrés ; documents par type et échéances sous 90 jours lus
  dans la vue du domaine pour une vitrine (`type_document`, `expire_dans_jours` si la vue l'a, sinon 0), table
  `diagnostics` pour l'immobilier ; workers et seuils communs. Questions : `domaine_des_questions` vérifie le
  code mais répond toujours sur l'immobilier tant que `nlsql.service` ne prend pas `domaine=` (#201).
  Empreintes : seul le groupe `openapi` régénéré (7 chemins, 7 nouveaux schémas, 6 modifiés, texte exact).
  `schema.d.ts` régénéré ; web : seulement les fixtures de test (`domaine`, `champs`, `listes`).
  Tests : `tests/interface/test_api_domaines.py`. Points ouverts pour P3-1b : brancher le paramètre
  `domaine` des questions sur le service de #201 ; libellés des colonnes de listes et de quelques champs
  (`devise`, `charges`, `locataires`) absents des domaines (repli : nom du champ, sans accents) ; décision
  par lot sur une cause qui toucherait deux domaines ; `/api/pipeline/progression` non filtré.
  Prochaine étape : retours sur la PR.
- **22 déc — #205 P3-1b (écrans par domaine)** : sélecteur global dans l'en-tête (`SelecteurDomaine`,
  `web/src/domaine.tsx` : `DomaineProvider` dans `Layout`, `useDomaine`, `useDomaines`, `useLibelleType`) :
  « Tous » + libellés de `/api/domaines`, mémorisé (`localStorage` « diagbase.domaine », try/catch ; code
  inconnu du serveur = « Tous »). Le domaine fait partie des clés de requête et part en `?domaine=` (suivi,
  file de revue, triage, suivant, tableau de bord, schéma, suggestions, historique) ou dans le corps
  (question, expert, export, assistant) ; « Tous » = requêtes et corps identiques à avant (`champDomaine`).
  Libellés de types tirés de l'API (suivi, file, fiche, dépôt). Dépôt : « Domaine des documents »,
  « Détection automatique » par défaut (indépendant du sélecteur). Fiche : détail générique
  (`DetailGenerique`, champs puis listes, « non lu », dates et nombres à la française) pour un domaine autre
  que l'immobilier ; l'immobilier garde son détail. Administration : doublons et fusions masqués hors
  « Tous »/Immobilier. Questions : autre domaine = exemples de `/schema` (`exemples`, nouveau champ), pas de
  mode expert ; écran remis à zéro au changement de domaine (`key`). API : `domaine` branché sur
  `ask`, `historique` (nouveau `?domaine=`), `suggerer` (cache du dictionnaire par domaine), `schema`
  (vue, libellés et dictionnaire du domaine), `repondre` (`QuestionAssistant.domaine`) ; 400 sur
  `DomaineInconnu` ; mode expert et export par filtres d'une vitrine → 400 « Le mode expert ne couvre pour
  l'instant que les diagnostics immobiliers. » ; `libelle_colonne(nom, domaine)` lit d'abord le domaine.
  `lister_alias` / `statistiques_retours` (nlsql) : aucune route ne les expose, rien à brancher. Détail
  générique : libellé cherché par clé (« devise », « charges », « locataires » étaient pris pour absents),
  colonnes de listes libellées par « <liste>.<champ> » ; libellés ajoutés dans `domaines/*/controle.py`
  (mandat du chef). Empreintes : seul `openapi` régénéré (historique, `QuestionAssistant`,
  `SchemaRequetes`). Tests : `tests/interface/test_api_questions_domaines.py`, Vitest
  `SelecteurDomaine.test.tsx`, `DetailGenerique.test.tsx` ; `mockFetch` répond lui-même à `/api/domaines`.
  Captures `domaine-*` (`web/scripts/captures_domaines.py`). Choix provisoires (issue #1) : expert
  immobilier seulement, dépôt en détection automatique quel que soit le sélecteur, « Tous » répond aux
  questions sur l'immobilier. Prochaine étape : retours sur la PR.
- **23 déc — #215 Sorties (export, webhooks, dépôt par lot)** : fonctionnalité globale, tous domaines.
  **Export** : `GET /api/rapports/export` (lecteur ; `?statut=`, `?domaine=`, `?format=csv|xlsx`) et
  `GET /api/revue/export` (relecteur ; même ordre que la file, `?domaine=`), module
  `api/export_listes.py` qui réutilise `nlsql.export` (CSV UTF-8 avec BOM, `;`, formules neutralisées,
  provenance) ; valeurs comme à l'écran (libellés d'état, de type, de domaine, dates jj/mm/aaaa hh:mm),
  10 000 lignes au plus (« tronqué » dans la provenance). L'export d'une réponse à une question existait
  déjà (`POST /api/requetes/export`). Écrans : liens « Exporter en CSV / en Excel » (`LiensExport`, liens
  simples avec le cookie) sur le suivi et la file de revue. **Webhooks** : tables `webhooks` et
  `webhook_envois` (`models.py`, migration `0021_webhooks` (renumérotée après `0020_jetons_mcp` de #221), réversible, une tête ; mandat du chef ;
  `tests/donnees/test_socle_domaine.py` attend maintenant la tête « 0021 »). Service `diagbase/webhooks.py`
  (nouveau fichier, à rattacher à Interface dans `CLAUDE.md`) : file d'envoi (« outbox ») remplie par
  `pipeline.states.transition` dans la même transaction (rapport versé / mis en revue / en erreur, filtre
  d'événement et de domaine, webhook actif), envoi par `run_once` du worker (`envoyer_en_attente`, `FOR
  UPDATE SKIP LOCKED`, jamais bloquant), signature `X-DiagBase-Signature: sha256=<HMAC>` du corps,
  en-têtes `X-DiagBase-Evenement` / `X-DiagBase-Livraison`, urllib sans redirection (aucune dépendance),
  délai 5 s, attentes 1 min / 5 min / 30 min / 2 h / 6 h puis « echec » (6 tentatives). SSRF : http(s)
  seulement, pas d'identifiant dans l'URL, localhost et adresses privées / boucle / lien local /
  réservées / multicast refusées à l'ajout (adresses littérales) et avant chaque envoi (résolution DNS,
  abandon immédiat) ; levée par `DIAGBASE_WEBHOOKS_URL_INTERNES=true` (lu dans l'environnement :
  `config.py` est au chef). Limite connue : la résolution et la connexion sont deux étapes (rebinding
  DNS possible), noté dans la PR. API admin `api/webhooks.py` : lister, créer (secret tiré au hasard si
  vide, affiché une seule fois, ensuite masqué « ••••abcd » ; 16 caractères au moins ; 20 webhooks au
  plus), pause / reprise (PATCH), suppression (journal compris), « test », journal des envois ; chaque
  ajout / pause / suppression est journalisé. Écran : section « Webhooks » de l'administration
  (`components/admin/Webhooks.tsx`). **Dépôt par lot** : `POST /api/rapports` accepte des archives .zip
  (`api/depot_lot.py`) ; un résultat par document (« lot.zip › dossier/a.pdf ») ; archive lue depuis le
  fichier temporaire, membre lu avec plafond (50 Mo + 1 octet quoi qu'annonce l'archive), 500 Mo
  décompressés et 1 000 entrées au plus par archive, 200 Mo par archive, 200 documents par envoi ;
  refusés : chemin absolu ou avec `..`, membre chiffré, archive dans l'archive ; ignorés : dossiers,
  `__MACOSX`, fichiers cachés. `LimitesDepot` gagne `taille_max_archive_mo`, `max_documents` ; `accept`
  ajoute `.zip`. Écran de dépôt : archive annoncée, avertissement de taille propre aux archives, résultat
  détaillé par document. `openpyxl` était déjà une dépendance : `pyproject.toml` inchangé.
  Empreintes : seul `openapi` régénéré (7 chemins nouveaux ou changés, 9 schémas). Tests :
  `tests/interface/test_api_exports_listes.py`, `test_depot_lot.py`, `test_webhooks.py` (faux transport,
  faux DNS : aucun réseau), `test_migration_webhooks.py` (SQLite + PostgreSQL) ; Vitest
  `Sorties.test.tsx`, `DepotPage.test.tsx`. Captures `sorties-*` (`web/scripts/captures_sorties.py`).
  Guide utilisateur : « Déposer une archive .zip », « Exporter une liste », « Webhooks ».
  Choix provisoires (posés sur l'issue #1) : calendrier des nouvelles tentatives, limites du lot,
  colonnes et plafond des exports, secret affiché une fois. Constaté en route : sur mobile, l'en-tête
  déborde (sélecteur de domaine + nom + « Se déconnecter », 474 à 511 px de large) ; existait avant,
  issue séparée. Prochaine étape : retours sur la PR.
- **23 déc — #226 Refonte visuelle (+ #222 en-tête mobile)** (`interface/issue-226-refonte`), d'après les
  maquettes validées par Alexandre le 23 déc. **Thème** (`web/src/styles.css`, en-tête réécrit) : variables
  CSS communes (`--paper`, `--surface`, `--ink`, `--ink-soft`, `--line`, états `--ok|signal|danger(-bg)`),
  accent par domaine sur `[data-domaine]` (immobilier #1d5c68, factures #3b4fb8, baux #7a3e8f, contrôles
  techniques #a35a00 ; « Tous » = ardoise neutre #44505c, choix provisoire) : `--accent` (fonds à texte
  blanc), `--accent-deep`, `--accent-soft`, `--accent-text` (liens), `--accent-line` (bordures, graphiques).
  `--petrol` n'existe plus. Piège noté : une variable qui en utilise une autre est calculée là où elle est
  déclarée, d'où `[data-domaine] { --accent-text: var(--accent) }`. Mode sombre sur `[data-theme="sombre"]`
  (`web/src/theme.tsx` : `useTheme`, choix dans `localStorage` « diagbase.theme » en try/catch, sinon
  `prefers-color-scheme` lu par `useSyncExternalStore`, `matchMedia` absent = clair ; `BoutonTheme`). Les deux
  attributs sont posés par `Layout` sur un `<div class="app">` (pas d'effet sur `document`). Contraste
  vérifié ≥ 4,5:1 pour tout texte, deux thèmes, cinq accents (script de calcul WCAG, résultats dans la PR).
  Polices Inter + Space Grotesk auto-hébergées (`@fontsource/inter`, `@fontsource/space-grotesk`, sous-ensemble
  latin, importées dans `main.tsx`). **En-tête** collant, verre, bande d'accent, sélecteur avec l'icône du
  domaine (« Domaine » reste le nom accessible), bouton clair/sombre 44 px ; ≤ 700 px : en-tête non collant,
  sélecteur + boutons sur une ligne, compte sur la suivante : 390 px de large mesurés pour les trois rôles sur
  six écrans (#222). **Accueil** (`/tableau-de-bord`, `web/src/accueil/`) : `Entete` (surtitre = domaine, h1
  « N factures attendent votre décision » / « … une relecture » pour un lecteur / « Rien n'attend de décision
  pour l'instant », texte et bouton « Déposer des … » par domaine dans `visuels.tsx`, illustrations SVG
  originales par domaine) ; `Indicateurs` (mêmes libellés qu'avant ; 4e = « Expirent sous 90 jours » si le
  domaine a une validité, sinon « Rejetés » ; anneau qui se dessine pour le taux) ; `Priorites` (5 premiers
  de la file de revue pour un relecteur, de `/api/rapports?statut=REVIEW_REQUIRED` pour un lecteur) ;
  `BlocDomaine` (documents par type en barres ; factures : « La revue apprend » avec `alias`) ;
  `BandeauAssistant`. Le reste du tableau de bord passe sous « Exploitation » (« Coût IA estimé » y devient un
  panneau). Manques notés (pas de chiffre inventé) : classes DPE, montants et fournisseurs des factures,
  séries par jour pour les courbes des KPI. **Effets** (CSS seul) : apparition au défilement
  (`animation-timeline: view()`) et dérive de l'illustration (`scroll()`) sous `@supports`, anneau et barres
  qui se dessinent, survol des cartes, tout dans `prefers-reduced-motion: no-preference`. **Fiche** : titre +
  pastille d'état, carte « Ce rapport attend une relecture » (écarts, erreurs bloquantes, « Relire ce
  rapport »), titres de panneaux sur bande, lignes du détail générique séparées. Autres écrans : thème seul.
  Aide de l'accueil mise à jour (2 étapes, cibles `accueil-priorites|domaine`). Tests : Vitest
  `accueil/Accueil.test.tsx` (6), `TableauPage.test.tsx` adapté (h1). API inchangée, empreintes identiques.
  Captures `refonte-*` (`web/scripts/captures_refonte.py`, démo `--domaine tous --n 80`, animations coupées).
  Reste : `docs/guide-utilisateur.md` cite encore « Coût IA » parmi les quatre chiffres (au chef) ; un test
  e2e de largeur à 390 px (Qualité). Prochaine étape : retours sur la PR.
- **23 déc — #231 Indicateurs par domaine et courbes** (`interface/issue-231-indicateurs`). **API** :
  `TableauDeBord` gagne `activite` (30 jours UTC, jours vides à zéro : déposés d'après `rapports.depose_le`,
  versés et stock en revue le soir d'après le journal, stock reconstitué en remontant depuis aujourd'hui ;
  `null` = journal purgé, pas zéro) et `indicateur` (`null` pour « Tous ») ; `RapportResume` gagne `tiers` et
  `montant` (factures : fournisseur et TTC lus dans `json_extrait`, unité inconnue = vide). Code commun dans
  `api/indicateurs.py`, contrat `diagbase/tableau_domaine.py` (`TableauSpec`, module feuille), une fonction
  par domaine dans `domaines/<code>/tableau.py` : classes A à G des DPE actifs, TTC par fournisseur (5
  premiers, avoirs déduits), loyer moyen hors charges par type, résultats des contrôles. Seuls les documents
  versés comptent ; `sans_valeur` et `en_revue` disent ce qui est laissé de côté. Requêtes agrégées, nombre
  fixe (testé), SQLite et PostgreSQL. Le registre `TABLEAUX` est écrit à la main dans `api/indicateurs.py`
  (`contrat.py` est au chef : à déplacer dans `Domain` s'il le souhaite). Empreintes : `openapi` seul.
  **Écran** : `accueil/Courbe.tsx` (courbe masquée aux lecteurs d'écran, phrase dessous, tableau « Voir
  l'activité jour par jour »), `accueil/BlocIndicateur.tsx`, colonnes « Fournisseur lu » et « TTC lu »,
  pastilles qui passent à la ligne à 390 px (le `nowrap` venait de `.data td`). Animation `devoile` sous
  `prefers-reduced-motion: no-preference`. Captures des quatre domaines : `captures_refonte.py` s'arrête si un
  élément dépasse ; `etaler_demo.py` étale les dates de la base de démo (sinon un seul pic, tout étant déposé
  le même jour). Choix à soumettre à Alexandre : loyer **moyen** par type pour les baux, avoirs déduits du
  total des factures, 4e carte sans courbe. Prochaine étape : retours sur la PR.
- **23 déc — #225 Deux lectures en désaccord** (`interface/issue-225-deux-lectures`). **API** : `lectures` sur
  l'écran de revue et la fiche (`api/lectures.py`, d'après `quality.verdicts.lire_alertes`, jamais le texte côté
  front) : par champ, les deux valeurs, leurs zones, `a_trancher`, `valeur_retenue`, et `a_reprendre` = ce que
  « Reprendre » met dans la case. `a_reprendre` est vide si l'exactitude n'est pas sûre : les alertes
  d'avant #236 arrondissaient à partir de 10 000 (les exactes ont toujours deux décimales) ; une mesure se saisit dans l'unité du domaine (« 3 ans » → 36 mois).
  Empreintes : `openapi` seul. **Écran** : `components/DeuxLectures.tsx` (revue avec saisie, fiche en lecture
  seule), cadres plein et tirets nommés dans `PageZones.tsx` ; `useZoneChoisie` remonté dans `RapportPage`. Rien
  n'est présélectionné. Lignes de liste : montrées mais non corrigeables (`set_path` ne connaît pas
  `liste[clé]`, issue #237, Contrôle). **Accueil** : 73 rapports pour 72 diagnostics est normal (même bien, type,
  visite et diagnostiqueur = un seul diagnostic) ; libellé précisé. Captures `deux-lectures-*` :
  `preparer_deux_lectures.py` (2de lecture d'une facture scannée modifiée) puis `captures_deux_lectures.py` ;
  `vide` et `liste` sont de vrais désaccords de la démo. À valider par Alexandre : textes, conversion en mois.
  Prochaine étape : retours sur la PR ; après #237, ouvrir la saisie des
  listes.
