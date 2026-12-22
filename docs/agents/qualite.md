# Équipe Qualité & CI

**Mission** : vérifier que tout marche vraiment, de bout en bout, sans avoir écrit le code testé ; tenir la CI,
Docker et le benchmark.
**Fichiers** : `tests/e2e/`, `.github/`, `Dockerfile`, `docker/`, `docker-compose.yml`, `.dockerignore`,
`benchmark.py`, `scripts/benchmark.py`, `scripts/check_coverage.py`, `docs/qa/`,
`docs/resultats.md`. **Tests** : `tests/test_benchmark.py`, `tests/e2e/`.

## Où en est le code (reprise du 5 déc)
CI verte (ruff, mypy, tests avec PostgreSQL 16, couverture du cœur ≥ 80 %, e2e Playwright). Benchmark sur 200
PDF (mode mock). **Jamais vérifié** : `docker compose up --build` sur un vrai poste, mode IA réel.

## Prochaines tâches (à confirmer par le chef)
1. (Fait) Job CI `web` et e2e Playwright sur l'interface React. L'HTMX est retiré (#96) : il n'y a plus
   d'e2e HTMX, seulement `tests/e2e/test_parcours_react.py`.
2. Guide pour qu'Alexandre valide lui-même `docker compose up --build` sur son ordinateur.
3. Rapport de relecture des PR à la demande du chef (`docs/qa/`).

## Questions à poser à Alexandre
Aucune en attente (seuil de couverture tranché : global 80 %).

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc : job CI `web` ajouté (Node 22, sauté si `web/package.json` absent) ; guide `docs/qa/docker.md`
  écrit d'après Dockerfile/docker-compose (aucun bug trouvé, Docker non exécuté ici). Options de seuil de
  couverture global postées sur l'issue #1, en attente d'Alexandre. Prochaine étape : e2e qui suit la bascule
  React ; retour d'Alexandre sur le guide Docker.
- 5 déc (lot 2, branche `qualite/benchmark-erp-docker-web`) : benchmark corrigé (issue #8 : `risques` apparié par
  `code`, test ajouté) et `docs/resultats.md` régénéré (200 PDF, seed 42 : texte 100 %, scans 98,0 %, ERP 100 %,
  termites 99,7 %, Carrez 99,8 %). Couverture : `scripts/check_coverage.py` contrôle aussi le global 80 %
  (décision d'Alexandre ; mesuré 94,5 % global, 97,4 % cœur). Docker : étape Node multi-stage, `web/dist`
  copié dans `/app/web-dist` + `DIAGBASE_WEB_DIST`, `.dockerignore` mis à jour, guide `docs/qa/docker.md`
  complété (`/app/`). Vérifié : `docker compose config`. **Non vérifié** : la construction de l'image elle-même.
  Prochaine étape : e2e Playwright qui suit la bascule React ; retour d'Alexandre sur le guide Docker.
- 6 déc (issue #44, branche `qualite/issue-44-e2e-react`) : e2e Playwright du parcours React
  (`tests/e2e/test_parcours_react.py`) : connexion (mauvais puis bon mot de passe) → dépôt de 6 PDF → suivi
  (filtre « À revoir ») → détail → revue (libérer, décision avec variante mémorisée + propagation) → actions
  secondaires (rejeter, relancer, forcer) → question, exports CSV/Excel, rejeu → écran étroit 390×844.
  Fixtures communes déplacées dans `tests/e2e/conftest.py` ; variable `DIAGBASE_E2E_CHROME` pour un Chrome
  système hors ligne. Les e2e HTMX sont conservés (tant que l'HTMX existe). CI : le job e2e installe Node,
  construit `web/dist` et installe Chromium Playwright. **Reste** : l'écran d'administration (#22, Interface)
  quand il existera ; l'issue #44 reste ouverte jusque-là.
- 6 déc (issue #44, branche `qualite/issue-44-e2e-administration`) : l'e2e React couvre maintenant
  l'administration (`test_administration_react`) : accès refusé au relecteur (lien absent, message, API 403),
  doublons (aperçu, annulation sans confirmation, fusion confirmée), standardisation (aperçu 2 lignes, application,
  rien à remplacer ensuite), comptes (création, changement de rôle). La démo n'a pas de biens en double
  (issue #54) : la fixture du test les crée dans la base du serveur (nouvelle fixture `var_dir`). Plus rien
  à faire sur #44.
- 6 déc (issue #72, branche `qualite/issue-72-benchmark-word`) : le benchmark compte les .docx (part Word de la démo
  par défaut, option `--docx-ratio`) et sépare PDF texte / scans / Word (précision, versés sans humain,
  interventions). `docs/resultats.md` régénéré (200 documents, graine 42 : 150 texte, 20 scans, 30 Word ;
  champs exacts texte 100 %, scans 98,4 %, Word 100 % ; versés sans humain 155/200 = 78 %). Chiffres à reporter
  dans `docs/choix-techniques.md` signalés sur l'issue #72. Rien en attente.
- 9 déc (issue #97, branche `qualite/issue-97-e2e-stable`) : parcours e2e React instable. Causes côté tests,
  corrigées : (1) clic perdu quand une liste se rafraîchit toute seule juste après son chargement : on
  attend `networkidle` avant de cliquer ; (2) la liste de suggestions du champ de question recouvre le bouton
  « Poser la question » selon la vitesse du serveur : on quitte le champ et on attend que la liste disparaisse ;
  (3) les boîtes de dialogue natives gérées par l'événement `dialog` de Playwright arrivaient parfois déjà
  fermées (l'action était annulée en silence) : `window.confirm` est remplacé dans la page (`auto_confirm`).
  Nouvelle fixture `new_page` : trace Playwright gardée dans `test-results/` seulement si le test échoue. La
  visite guidée (#98) ne s'ouvre jamais en navigateur piloté : rien à gérer. Les e2e HTMX n'existent plus.
- 10 déc (issue #117, branche `qualite/issue-117-liasses-docker-benchmark`) : l'image Docker génère la démo
  avec `--liasses 5` (le worker les dépose et les découpe). Benchmark : option `--liasses N` (défaut 10 dans
  `scripts/benchmark.py`, 0 dans `run()`), mesurée **dans une base à part** (`measure_liasses`, fonctions
  séparées en fin de `diagbase/benchmark.py`) : liasses découpées exactement (type détecté + pages, d'après
  `verite_liasses.json`) et champs exacts des rapports découpés ; un diagnostic mal découpé compte tous ses
  champs faux. Un test vérifie que les liasses ne changent aucun chiffre des rapports simples. Mesures
  (200 + 10 liasses, graine 42) : 10/10 liasses découpées exactement, 33/33 diagnostics, 100 % des 1000
  champs. `docs/resultats.md` régénéré : les chiffres des 200 rapports ont bougé **à cause du code déjà
  fusionné dans main** depuis le 6 déc (vérifié : même résultat avec `--liasses 0`) : scans 98,4 → 98,8 %,
  localisation ajoutée (texte 100 %, scans 95,8 %), coût 1,26 → 1,25 cent. Le README (au chef) cite encore
  98,4 %. Docker non construit ici (pas de démon) : c'est le workflow `docker` de la CI qui le vérifie.
- 11 déc (issue #137 = P1-0, branche `qualite/issue-137-non-regression`) : empreintes de non-régression avant
  le rangement en domaines. `tests/qualite/empreintes.py` calcule les données, `tests/qualite/empreintes.json`
  (versionné) garde leurs SHA-256, `tests/qualite/test_non_regression.py` les compare (≈ 25 s, tourne par
  défaut). Figé : `build_messages` (8 types × 1re tentative / reprise), schémas JSON (contenu et ordre des
  clés), SQL de la vue (SQLite et PostgreSQL, versions 1 à 3, plein texte), colonnes et libellés (colonnes,
  champs, verdicts, statuts, choix de revue), OpenAPI (par chemin, par schéma, texte exact), démo graine 42 de
  40 documents (4 scans OCR, 6 Word) : sorties du lecteur mock, positions, évaluations du moteur qualité
  (« aujourd'hui » figé au 11/12/2026), pipeline complet (statut, score, reprises, JSON, évaluation), confiance
  par champ, lignes de la vue (sans `est_valide` / `expire_dans_jours`), dictionnaire, traduction mock de 45
  questions × 2 dialectes (avec le verdict du garde SQL). Environnement neutralisé (aucune variable
  `DIAGBASE_*`). Vérifié : deux exécutions identiques ; un espace ajouté au prompt fait échouer le test.
  Régénérer = accepter un changement : `python -m tests.qualite.empreintes --regenerer` (`--sortie DIR` écrit
  les données lisibles pour comparer avant/après). Benchmark : `scripts/compare_resultats.py avant.md après.md`
  (ignore la ligne « Généré le … »). Limite : l'OCR dépend de la version de tesseract ; une machine avec un
  autre tesseract peut voir changer les empreintes des 4 scans (régénérer sur `main` avant la phase 1).
  Note : `mypy` lancé avec le Python système (mypy 2.3) signale `nlsql/dictionary.py:68` ; avec `.venv`
  (installé comme le dit CLAUDE.md) tout passe.
- 17 déc (branche `qualite/empreintes-tesseract`) : la CI de `main` échouait sur 4 groupes d'empreintes
  (`demo.confiance`, `demo.lecture_mock`, `demo.localisation`, `demo.pipeline`) car `ubuntu-latest` est passé
  à Ubuntu 26.04 (tesseract 5.5.0, leptonica 1.86.0) alors que les empreintes viennent de tesseract 5.3.4 /
  leptonica 1.82.0 (Ubuntu 24.04). Les 5 groupes par document sont coupés en deux : `<groupe>` (PDF texte et
  Word, toujours comparés) et `<groupe>.scans` (les 4 scans, d'après `verite_terrain.json`). L'entrée `_ocr`
  d'`empreintes.json` garde tesseract, leptonica et langue ; avec un autre OCR les tests `*.scans` sont
  sautés avec « attendu … / trouvé … » et la CLI ne les compare pas (`--regenerer` réécrit aussi `_ocr`).
  Régénération vérifiée : `main` donnait « identiques » avant, et les valeurs fusionnées sont identiques à
  l'ancien fichier (seul le découpage change). Job `lint-test` épinglé sur `ubuntu-24.04` (scans comparés en
  CI) et `tesseract --version` affiché dans le log. Prochaine étape : quand on passera à 26.04, régénérer
  les scans sur une machine 26.04 (à décider avec le chef).
- 18 déc (issue #149 = P1-9, branche `qualite/issue-149-p1-9-benchmark`) : le contrôle des lignes versées
  passe derrière le contrat. `Score` déménage dans `diagbase/benchmark_domaine.py` (module feuille) et
  `BenchmarkSpec.check_committed` renvoie `dict[str, Score]` ; `immobilier/benchmark.py` contient le code de
  l'ancien `measure_base` (tel quel, la session est fournie par l'appelant) et la comparaison tolérante
  (`values_match`, ex-`_eq`). `benchmark.measure_base` ouvre la session et appelle
  `get_domain("immobilier").benchmark.check_committed` ; `benchmark.py` ré-exporte `Score`, `FIELD_KIND` et
  `_eq` jusqu'à P1-10. Le dernier « déplacement à faire » de `test_domaines.py` (fichier du chef) est retiré
  avec sa fonction de test, devenue vide. `scripts/compare_resultats.py` masque aussi les durées d'horloge
  (« en 51.9 s » → « en … s », le reste de la ligne reste comparé). Vérifié : benchmark complet identique à
  `main` (hors date et durées), empreintes identiques, e2e verts.
- 18 déc (issue #176, branche `qualite/issue-176-e2e-stable`) : `test_parcours_react` disait parfois
  « 1 autre(s) rapport(s) corrigé(s) » au lieu de 2. Cause, côté produit : une décision commite son alias
  puis le propage aux autres rapports en revue ; le rattrapage des alias du worker intégré (toutes les 0,5 s)
  voyait le nouvel alias entre les deux et corrigeait lui-même un des rapports, que la propagation ne comptait
  donc plus. Correction minimale (fichiers Contrôle et Pipeline, signalée dans la PR) :
  `rejouer_alias_file(..., attente_s=…)` ignore les alias de moins de `REJEU_ATTENTE_SECONDES`
  (= borne de la propagation 10 s + 5 s), et `workers.run_once` passe cette attente ; appel direct sans
  attente inchangé. Test déterministe `tests/qualite/test_propagation_concurrente.py` (passe du worker placée
  dans la fenêtre ; rattrapage toujours fait après l'attente). Preuve e2e : avec une pause de 1,5 s injectée
  (non commitée) avant la propagation, l'e2e échoue comme en CI sans la correction et passe avec ; 5 e2e
  complets verts d'affilée. Assertion de l'e2e inchangée.
- 19 déc (issue #185 = P2-0c, branche `qualite/issue-185-p2-0c-benchmark-domaine`) : benchmark par domaine
  et corpus de non-confusion. `scripts/benchmark.py --domaine CODE` (répétable, choix = registre ; défaut :
  tous, dans l'ordre du registre, l'immobilier en premier). `benchmark.run(..., domaine=)` génère la démo par
  `DemoSpec.generate` (plus d'appel direct au générateur immobilier) et contrôle les lignes versées par
  `BenchmarkSpec.check_committed` du domaine ; `run_domaines` mesure chaque domaine dans `<travail>/<code>`.
  `BenchmarkSpec.options` (nouveau champ, défaut vide) déclare les mesures facultatives qu'un domaine sait
  faire (immobilier : `liasses`, `scans_abimes`) : elles ne sont passées qu'à ces domaines, et `run` refuse
  une option non déclarée. `docs/resultats.md` : un seul domaine = exactement le rapport d'avant (format
  inchangé, non régénéré) ; plusieurs = les rapports à la suite, chacun titré « Résultats du benchmark —
  <libellé> » ; `--domaine x` n'apparaît dans la ligne de commande que si la mesure ne couvre pas tous les
  domaines. Corpus de non-confusion (`tests/qualite/test_non_confusion.py`) : pour chaque domaine du registre,
  16 documents de démo (graine 185, Word si le générateur a `docx_ratio`, scans compris) lus comme au dépôt ;
  aucun ne doit être détecté dans un autre domaine (non reconnu permis : ce n'est pas une confusion) et chaque
  type du domaine doit être reconnu au moins une fois. Cas difficiles écrits à la main (`HARD_CASES`) :
  un DPE qui cite bail et factures (actif) ; un bail qui cite DPE et ERP annexés (sauté tant que `baux`
  n'est pas enregistré, s'active seul). Reste en phase 2 : `LIST_KEYS`, `values_match` en import de haut
  niveau, `mesure_lecture` / `mesure_reelle` / `audit_directory` (Extraction) appellent encore l'immobilier ;
  format multi-domaine de `docs/resultats.md` à confirmer avec Alexandre quand la 1re vitrine arrive.
- **20 déc — issue #192 (listes du benchmark par le registre)** : `benchmark.LIST_KEYS` (copie figée des listes
  immobilières) disparaît. `compare()` apparie les lignes d'une liste par `ListSpec.key` du domaine du type
  attendu (`list_keys_of(expected)`, registre lu dans la fonction ; type absent ou inconnu : tous les domaines,
  le premier l'emporte, comme la localisation). Aucun champ ajouté au contrat : `Domain.lists` suffit, une
  vitrine (contrôle technique `defaillances[]`, baux `locataires[]`) n'a rien à faire de plus. Test du chef
  `test_lists_match_every_existing_copy` adapté d'une ligne (`list_keys_of({"type_diagnostic": "DPE"})`) ;
  `docs/domaines.md` §2.2 et §3.1 mis à jour. Immobilier identique à main ; factures `--n 30` : `lignes.*`
  passent de 0 % à 96,6 %. Tests : `tests/qualite/test_benchmark_listes.py`. Reste : `values_match` en import
  de haut niveau, mesures d'extraction encore immobilières.
- **22 déc — issue #206 (P3-3, benchmark et e2e par vitrine)**, branche `qualite/issue-206-benchmark-vitrines`.
  `BenchmarkSpec` gagne trois champs facultatifs (mandat du chef, `docs/domaines.md` §2.2) : `values_match`
  (comparaison du relecteur simulé, défaut `same_value`), `manual_fields` (champs que le relecteur saisit quand une
  erreur bloquante les nomme : les trois champs immobiliers sortent de `simulate_review`) et `report`
  (`ReportTexts` : mots du rapport par domaine, défauts génériques). `simulate_review(…, domaine)` et `to_markdown`
  ne contiennent plus rien d'immobilier (hors sections liasses / scans abîmés, options de l'immobilier seul). Le
  relecteur simulé ne tranche jamais un écart écrit dans le document (le rapport reste en revue) : comportement
  inchangé, désormais compté (`statuts_finaux`). `docs/resultats.md` : en-tête (commande, tableau « Synthèse »
  des 4 domaines) puis une section par domaine, l'immobilier en tête ; `--n` = immobilier, `--n-vitrine`
  (défaut 30) = chaque vitrine. `scripts/compare_resultats.py --domaine CODE` compare une section. Vérifié : section
  immobilier **identique à main** ; une ligne diffère du rapport commité le 11 déc (scans abîmés « bruit », verdicts
  en revue 13 → 17), due à 9bd2512 (#128, alerte sur les verdicts illisibles des scans, fusionné le 17 déc ;
  trouvé par bisection). Vitrines identiques aux mesures des PR du chef (factures 13/30 versés, 5 économisées ;
  baux 10/30, 9 ; contrôles 18/30, 4). `diagbase demo --domaine CODE|tous` (`cli.demo`, `cli.seed_vitrine`,
  mandat du chef ; défaut inchangé) ; le worker Docker charge `--domaine tous` (200 + 30 par vitrine, décision
  d'Alexandre du 11 déc ; vérifié par le workflow `docker`). Parcours factures par l'API
  (`tests/qualite/test_parcours_factures_api.py`, en processus, ≈ 4 s) : dépôt avec `domaine="factures"`, revue
  avec alias de fournisseur, correction en chaîne de l'autre facture, question par `nlsql.service.ask` ; la même
  question par `/api/requetes/question` est en `xfail(strict=True)` tant que #205 ne transmet pas `domaine`
  (retirer le marqueur à la fusion de #205). Empreintes identiques. Reste : captures par domaine et e2e écran
  (après #205) ; `diagbase demo --domaine` à citer dans le guide développeur / README (chef, P3-4).
