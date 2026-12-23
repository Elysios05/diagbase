# Équipe Extraction

**Mission** : du document au JSON validé — texte, OCR de repli, routage par type, prompts et schémas,
fournisseur IA (litellm) et mock déterministe.
**Fichiers** : `diagbase/extraction/`. **Tests** : `tests/test_extraction.py` (+ `tests/extraction/`).
**Spec** : §3. **Contrat dont tu es propriétaire** (changement = issue au chef) : `extraction/schemas.py`.

## Où en est le code (reprise du 5 déc)
Fait : extraction routée par type (DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez), OCR tesseract
de repli avec lecture des grilles scannées par colonnes, mock déterministe, estimation du coût. Benchmark :
100 % des champs exacts sur PDF texte, **73,7 % sur scans** (`docs/resultats.md`).

## Prochaines tâches (à confirmer par le chef)
1. **Scans** : améliorer la séparation localisation / observation dans les grilles scannées (principale source
   d'erreur) ; objectif chiffré à fixer avec Alexandre, mesuré par le benchmark.
2. ~~Documents **Word (.docx)**~~ : lecture faite (#32) ; dépôt #51, écran #52.
3. Mode IA réel : jamais mesuré (pas de clé) ; préparer `scripts/benchmark.py --reel` pour qu'Alexandre le lance.

## Questions à poser à Alexandre
Fournisseur et modèle réel ; plafond de coût par rapport ; objectif de précision sur scans.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc — **Précision des scans** (branche `extraction/precision-scans`, **PR #9**, en attente de relecture).
  - Mesure : `scripts/benchmark.py --n 200 --seed 42` (sortie hors `docs/`) + 4 jeux de contrôle
    (graines 1 à 4, 300 rapports, scans seuls) pour éviter de régler « sur mesure » la graine 42.
  - **Scans, comparaison corrigée des risques ERP** : graine 42 : 88,6 % → 97,3 % ; 5 jeux (4 024 champs) :
    81,6 % → 95,7 % ; jeux jamais regardés pendant le réglage (graines 3 et 4) : 77,0 → 94,5 % et 82,8 → 93,9 %.
    Benchmark officiel tel quel : 79,8 % → 88,9 % (écart dû au bug ci-dessous). PDF texte : 100 % (4 975/4 975,
    et 7 735/7 735 sur la graine 3). Localisation 89,3 → 99,1 %, observation 89,3 → 98,3 % (233 points).
  - Ce qui a changé : OCR — lignes tesseract d'une même rangée recollées après correction de l'inclinaison
    (en-têtes de grille coupés en deux), bordures « | » ignorées dans les grilles, mots sûrs (≥ 80 %) lus par une
    seule des deux passes psm 4/6 ajoutés (psm 4 perdait des « NON » devant « EXPOSÉ » : verdict inversé).
    Lecture — grilles lues par le **nom de colonne** de l'en-tête (localisation et observation ne se mélangent
    plus, même quand l'une est vide ou que la colonne Résultat a disparu), ligne « Localisation : … - Observation
    : … » sous un point, puces narratives OCR (« — EO1 », « EOS », « = RO2 »), bruit de pointillés en fin de
    libellé, valeurs de formulaire nettoyées, « CI. » → « Cl. ».
  - Bug trouvé dans le benchmark (équipe Qualité) : les risques ERP ne sont jamais appariés → issue #8.
  - Objectif chiffré : options postées sur l'issue #1 (recommandé : 95 % sur scans et aucun verdict faux), en attente d'Alexandre.
  - Reste (prochaine étape) : les erreurs restantes sont surtout des mots mal lus par tesseract (codes
    effacés, « Crae 1 » pour « Chambre 1 ») dans les tableaux à bordures. Piste testée, non livrée : effacer les
    traits du tableau avant OCR (Pillow seul) — gros gain sur certains scans, perte sur d'autres ; à reprendre
    comme 3e passe choisie par score. Le mode IA réel n'est toujours pas mesuré.
- 6 déc — **Zéro verdict faux** (branche `extraction/zero-verdict-faux`, **PR #16**, en attente de relecture ; lot 3). Décision d'Alexandre (6 déc) :
  objectif scans **≥ 95 % de champs exacts ET zéro verdict faux** (verdict vide ou en revue : acceptable ;
  inversé ou inventé : jamais).
  - Outil de mesure : `python -m diagbase.extraction.verdicts --seed S --n N [--scans-seuls]` (liste chaque
    verdict faux et chaque verdict vide, + précision des champs selon la règle du benchmark). Verdicts suivis :
    classes énergie/GES, présences amiante/plomb/termites, zone sismique, radon, résultat des points,
    résultat des matériaux, exposition des risques ; un élément de liste inconnu du document avec un verdict
    compte comme « inventé ».
  - Avant (main) : 8 verdicts faux sur scans (graines 2, 3, 4, 5), 0 sur PDF texte. Après : **0 partout**
    (graines 42, 1 à 6 ; 5 et 6 jamais regardées avant la mesure finale). Champs exacts sur scans, 7 graines :
    95,1 % → 96,3 % (5 656 champs) ; graine 4 seule sous 95 % (94,3 %).
  - Corrections : en OCR, tout verdict hors vocabulaire (« AUTRE: Œ ») est **vidé avec l'alerte
    `verdict illisible : <champ> (lu « … »)`** (en PDF texte, « AUTRE: … » reste : c'est ce qui est écrit) ;
    classe DPE lue seulement si une seule majuscule A–G isolée termine la valeur (« 9 D » → D, « À » → vide) ;
    code à un seul chiffre (« RO ») = illisible (plus de « R00 » inventé), le risque reste avec code vide et une
    alerte ; grille amiante OCR sans bordures (« Mat. . : Loc... Rés. », résultat collé, « Absence . ») ;
    détection du type tolérante à « D' ÉLECTRICITÉ » (deux scans entiers non lus sur la graine 6).
  - Prompt du vrai modèle : même règle (verdict illisible → null + alerte).
  - **Constat moteur qualité** : un verdict vidé + alerte ne part **pas** en revue (score 91–94, versé) →
    **issue #15** (option recommandée : alerte `verdict illisible : ` = erreur bloquante, côté Contrôle).
    Test `xfail(strict=True)` dans `tests/extraction/test_verdicts.py` à retirer quand c'est fait.
  - Test de non-régression : `tests/extraction/data/ocr_verdicts.json` (18 sorties tesseract de scans
    synthétiques, dont tous ceux qui donnaient un verdict faux) lu par le mock sans tesseract ; + 1 test OCR
    réel (2 scans, sauté sans tesseract fra).
  - Reste : précision des champs sur scans < 95 % sur la graine 4 (94,3 %, erreurs de lecture diffuses :
    libellés, noms) ; matériau et localisation collés par l'OCR (« Conduit Chambre 2 ») non séparés (pas de
    devinette). Prochaine étape : 3e passe OCR sans traits de tableau, choisie par score.
- 6 déc — **Points de contrôle vus mais illisibles** (branche `extraction/points-illisibles`, **PR #21**, en attente de relecture ; lot 5). Décision
  d'Alexandre (6 déc) : une ligne de tableau vue mais illisible sur un scan est signalée par l'alerte
  `verdict illisible : resultat.<liste>[<clé>].<verdict> (lu « … »)` → le moteur qualité l'envoie en revue (#15).
  - Cas couverts : code lisible / résultat illisible (« G05 | … | Ce » : point gardé, résultat vide) ; code
    illisible (clé `illisible`, alerte seule, rien n'est rattaché à un point) ; ligne de grille amiante sans
    résultat lisible ; risque ERP au code illisible (« RO »). Lignes hors tableau (légende, pied de page,
    poussières « CT eee ee ») ignorées. Puce amiante lue même quand l'OCR change le tiret en « = ».
  - Mesure (`/tmp`, hors dépôt, OCR en cache ; graines 42 n=200, 1 à 6 n=300) : rapports scannés avec cette
    alerte — 42 : 1 (rapport_0035), 1 : 0, 2 : 3, 3 : 1, 4 : 4, 5 : 0, 6 : 3 ; **0 alerte sur 1 800 PDF texte** ;
    **0 verdict faux** partout ; toutes les lignes illisibles de liste sont désormais signalées. Moteur :
    graine 42, rapport_0035 → `REVIEW_REQUIRED` (score 88), erreur « résultat du point de contrôle G05 (lu « Ce ») ».
    Les verdicts simples encore vides sans alerte (plomb, sismicité, classes) partent déjà en revue (vérifié
    graine 1 : rapport_0097 et 0235 en `REVIEW_REQUIRED`).
  - Tests : `tests/extraction/test_points_illisibles.py` + `data/ocr_points_illisibles.json` (sorties tesseract
    figées, sans tesseract) ; test « aucune alerte sur PDF texte » (graine 11, 60 rapports).
- 6 déc — **Documents Word (.docx)** (issue #32, branche `extraction/issue-32-documents-word`, **PR #53**, en attente de relecture).
  - Lecture : `diagbase/extraction/wordtext.py` (python-docx, nouvelle dépendance ajoutée à `pyproject.toml`
    dans la PR, à approuver par le chef). Texte au même format que les PDF : paragraphes = lignes, tableaux =
    `cellule | cellule`, en-tête de page d'abord, pied de page à la fin ; contrôles de contenu, zones de texte,
    sauts de ligne, cellules fusionnées (fusion horizontale lue une fois, fusion verticale = cellule vide : rien
    recopié). `service.read_document` reconnaît le format **au contenu** (le dépôt stocke tout en `.pdf`).
  - Rien deviné : cases à cocher rendues ☒/☐, ligne jamais lue par l'heuristique (champ vide → revue) + alerte
    `case à cocher : verdict à lire sur le document (« … »)` ; modifications suivies lues acceptées + alerte ;
    images jamais OCRisées (alerte) ; `.doc` 97-2003 refusé avec alerte ; .docx corrompu → alerte. Les alertes du
    document Word passent aussi avec le fournisseur mock.
  - Mesure (en attendant les .docx de la démo, #31) : `tests/extraction/docx_factory.py` réécrit chaque rapport
    fictif du générateur comme on le taperait sous Word (tableaux, tabulations, paragraphes non coupés). Graines
    42 (n=200), 1 et 7 (n=300) : **100 % des champs (22 521/22 521), 2 741/2 741 verdicts, 0 verdict faux**.
    Test : graine 11, 48 rapports. À refaire sur les vrais .docx de #31 quand ils existeront.
  - Hors de mes fichiers : dépôt côté pipeline → **issue #51** ; API/écran (types acceptés, téléchargement d'un
    .docx) → **issue #52**. Questions à Alexandre (issue #1) : lire ou non les cases à cocher (recommandé : non),
    modifications suivies (recommandé : lues acceptées + alerte) ; comportements recommandés déjà en place.
- 6 déc — **`type_force`** (branche `extraction/issue-65-type-force`, issue #65). `run_extraction(..., type_force=None)` :
  si donné, `detect_type` n'est pas appelé ; prompt, schéma et heuristique du type forcé ; `type_detecte` = ce type ;
  alerte « type de diagnostic forcé par une personne : X ». Code inconnu → traité comme type non reconnu (rien deviné).
  Tests : `tests/extraction/test_type_force.py` (dont parcours reclasser → extraire via le worker). Aucune décision produit.
- 6 déc — **Troisième lecture OCR sans traits de tableau** (issue #33, branche
  `extraction/issue-33-troisieme-lecture-ocr`, **PR #85**, en attente de relecture).
  - `pdftext.erase_rules` : page en gris, traits de tableau effacés (suite d'encre ≥ 100 px à 300 dpi, ligne
    par ligne puis colonne par colonne, Pillow seul) et gris clair des en-têtes blanchi. Tesseract la relit
    (psm 4) ; `render_best_rows` garde, **rangée par rangée**, la lecture dont la confiance moyenne est la plus
    haute (jamais de mélange mot à mot, mesuré moins bon ; une rangée vue seulement sans traits est ignorée).
  - Mesure (OCR en cache, `/tmp/m33/measure.py`, hors dépôt ; avant = main après #65 ; scans) — champs exacts :
    42 : 98,41 → 98,84 % ; 1 : 98,14 → 98,48 ; 2 : 97,09 → 97,42 ; 3 : 96,02 → 96,30 ; **4 : 94,88 → 95,79** ;
    5 : 95,33 → 96,31 ; 6 : 96,33 → 97,56 (total 5 462 → 5 499 / 5 656). **0 verdict faux** partout ;
    rapports avec alerte « verdict illisible » : 12 → 11 ; PDF texte : 100 % et 0 alerte (7 graines,
    inchangé). Par rapport : 34 gagnent, 9 perdent 1 à 3 champs (dont graine 3 rapport_0168, qui part en
    revue avec une alerte).
  - Coût : une passe tesseract de plus par page scannée (~ +50 % de temps OCR).
  - Tests : `tests/extraction/test_troisieme_lecture.py` (sans tesseract).
  - Objectif ≥ 95 % sur chaque graine et zéro verdict faux atteint. Reste : erreurs de lecture diffuses
    (noms, libellés), matériau et localisation collés par l'OCR.
- 9 déc — **Mesure en mode IA réel, prête à lancer** (issue #34, branche `extraction/issue-34-mode-ia-reel`).
  Décision d'Alexandre (via le chef) : fournisseur **Anthropic**, plafond **2 €**. Modèle léger par défaut :
  `anthropic/claude-haiku-5-5` (prix lus dans la table de litellm : 0,10 $ / 0,50 $ par million de jetons ;
  modifiable par `--modele` ou `DIAGBASE_AI_MODEL`).
  - Outil : `diagbase/extraction/mesure_reelle.py` (tests : `tests/extraction/test_mesure_reelle.py`, faux
    fournisseur, aucun réseau). Il vérifie la clé `ANTHROPIC_API_KEY`, génère la démo, tire `--n` documents
    (défaut 20, reproductible), **estime le coût avant** (taille réelle du prompt, taille de la réponse d'après
    la vérité terrain, marge ×1,3) et demande confirmation (`--oui` pour s'en passer). Pendant la mesure :
    arrêt propre avant tout appel qui dépasserait le plafond ; arrêt après 3 échecs d'appel de suite (clé
    refusée, quota). Rapport Markdown (champs exacts par source et par type, verdicts faux/vides, coût réel
    contre estimé, erreurs) écrit dans `var/mesure_reelle/` (option `--sortie`), jamais dans `docs/`.
  - Pas-à-pas pour Alexandre :
    1. Créer une clé sur https://console.anthropic.com (Settings > API keys ; ajouter quelques euros de crédit
       dans Billing, sans lien avec un abonnement Claude).
    2. `pip install -e ".[dev,llm]"` (installe litellm).
    3. `export ANTHROPIC_API_KEY=sk-ant-...` (la clé reste dans le terminal, jamais dans le dépôt).
    4. `python -m diagbase.extraction.mesure_reelle` : lit l'estimation, répond `o`. Options : `--n 20`,
       `--plafond 2`, `--modele anthropic/...`, `--graine 42`, `--sortie dossier`.
    5. Lire le rapport dans `var/mesure_reelle/`. Objectif : >= 95 % de champs exacts, zéro verdict faux.
  - Autres fournisseurs possibles (même commande, autre `--modele` et autre clé), du moins cher au plus cher
    selon la table litellm : `anthropic/claude-haiku-5-5` (0,10 / 0,50 $), `anthropic/claude-sonnet-5-5`
    (2 / 10 $), `anthropic/claude-opus-5` (5 / 25 $). Les scans exigent tesseract installé (lecture locale).
  - Limite : le taux 0,92 €/$ est une approximation (`--eur-par-usd`) ; l'estimation est prudente mais pas
    exacte. Prochaine étape : Alexandre lance la mesure, on reporte les chiffres ici.

### Découpage (#106)
- 10 déc — **Découpage d'une liasse en diagnostics** (issue #106, branche `extraction/issue-106-decoupage`).
  - `diagbase/extraction/decoupage.py` : `decouper(PdfText) -> list[Segment]` (`Segment(type, page_debut,
    page_fin, raisons)`, pages à partir de 1, bornes comprises), `decouper_pages(list[str])`,
    `pages_du_texte(PdfText)` (lit les marques `[page N]` ; un Word sans marque = 1 page) et
    `extraire_pages(pdf_bytes, debut, fin) -> bytes` (pypdfium2). Pur : ni base ni réseau ; pages scannées =
    texte OCR déjà produit par `extract_text`.
  - Règles : page **titrée** (un seul intitulé de rapport dans ses 4 premières lignes, recollées car les
    titres longs sont coupés sur les scans) ; page de garde (« Dossier de diagnostic technique », « DDT »)
    ou sommaire (« Sommaire », « Table des matières », ou intitulés de plusieurs types) → aucun segment ;
    page **typée** (intitulé plus bas, scan bruité) ; sinon page **indécise** (vide, annexe, simple mention) →
    rejoint le segment précédent. Un type différent ouvre un segment, le même type le prolonge. Aucun type
    trouvé → un seul segment de type inconnu sur tout le document (un PDF d'un seul diagnostic donne
    toujours un seul segment).
  - Choix techniques (à confirmer, posés sur #1) : pages indécises **avant** le premier diagnostic →
    rattachées au premier segment (aucune page de diagnostic perdue) ; garde/sommaire **au milieu** →
    rattachés au segment précédent (idem) ; en tête → ignorés.
  - `detection.py` : ajout de `type_scores` et `title_types` (`detect_type` inchangé).
  - Mesure en attendant #102 : `tests/extraction/liasse_factory.py` concatène 2 à 5 rapports de types
    différents du générateur (20 % avec page de garde, 15 % avec sommaire, 15 % des rapports suivis d'une
    annexe photos sans titre), scans compris (OCR tesseract réel). Graines 42 (60 liasses), 1, 2, 3
    (100 chacune) : **1 263/1 263 segments exacts (type + pages), 100 %**, dont 418/418 dans des liasses
    contenant des scans. Test : graine 7, 25 liasses PDF texte, ≥ 95 % exigé (100 % obtenu), et chaque
    segment découpé par `extraire_pages` est relu du bon type.
  - Limite : les rapports du générateur tiennent sur 1 page et portent tous leur intitulé en tête ; les vraies
    liasses (rapports de plusieurs pages, annexes citant un autre diagnostic) seront plus dures. Un intitulé
    complet cité dans une annexe (« repérage amiante ») ouvre un segment.
  - Reste : refaire la mesure sur les liasses de #102 (`--liasses`) quand elle sera fusionnée ; l'intégration
    au dépôt est une issue Pipeline.
- 10 déc — **Localisation des valeurs dans la page** (issue #103, branche `extraction/issue-103-localisation`).
  - `diagbase/extraction/localisation.py` : `localiser(pages, extraction) -> {chemin: [Zone]}` (format de #102 :
    points PDF, origine en haut à gauche, page à partir de 1 ; chemins `bien.adresse`,
    `resultat.points_controle[2].resultat`, `extrait_justificatif`). `values_to_locate` liste les valeurs non
    nulles (hors `type_diagnostic`, `alertes`, `niveau_confiance`). `PdfText.pages` garde les mots et leurs
    boîtes de chaque page (pdfplumber ; pour un scan, les mots tesseract d'où vient le texte) ; `None` pour un
    Word. `run_extraction` remplit `ExtractionOutcome.positions` (jamais bloquant : erreur → `None`, loguée).
    Les anciens caches de texte sans mots sont relus une fois.
  - Comparaison tolérante (casse, accents, espaces, coupures de ligne, ponctuation, virgule/point, zéros
    finaux, milliers, dates `19/09/2017`, `06.09.2022`, `1er octobre 2023` pour `2017-09-19`…). Sur un scan
    seulement : « m? » = « m² », « CI. » = « Cl. », chiffres de code lus O/I/S (« ROI » = R01). Rien deviné :
    « 65,3 » n'est jamais 65.2, « R0O3 » n'est pas R03.
  - Contexte : libellés de l'heuristique (`LABELS`) pour les champs simples, code/matériau de la ligne pour
    les listes. Plusieurs occurrences : la plus proche (même ligne d'abord, puis ligne en dessous ; jamais
    au-dessus ni à gauche de son libellé), sinon toutes. Valeurs courtes (« D », « 2 ») et codées : seulement
    près de leur contexte ; verdicts de ligne seulement sur la ligne de leur code.
  - Valeurs codées (demande du chef, via #104) cherchées sous leur forme écrite : `CONFORME` « C »/« conforme »,
    `ANOMALIE` « A », `NON_VERIFIABLE` « NV », `ABSENCE` « Non »/« Abs. »/« Non exposé », `PRESENCE`
    « Exposé » (jamais précédé de « non »), `APPARTEMENT` « App. » ; phrases des rapports rédigés
    (« il n'a pas été repéré », « Aucun revêtement ne présente… »). Mot unique sans libellé accepté seulement
    pour le type de bien (« un appartement », « un local commercial ») : jamais pour un verdict (titre
    « … présence de termites », légende « C = conforme »).
  - Mesure (fournisseur mock, `/tmp/m103`, hors dépôt) : **PDF texte 100 % (8 131/8 131)** sur graines 42
    (n=80) et 7 (n=300) ; **scans 98,3 % (2 937/2 988)** sur graines 42, 7, 1, 2, 3. Restent sans zone sur
    scan : codes mal lus par tesseract (« R0O3 », « Go02 ») et donc le verdict de leur ligne (risques ERP
    87 %, résultats de points 91 %). Contrôle visuel des zones sur un scan de gaz : correctes.
  - Benchmark : part localisée par source et par champ (`diagbase/benchmark.py`, autorisé par #103).
  - Tests : `tests/extraction/test_localisation.py` (pages faites à la main, PDF texte générés, scans générés
    si tesseract fra) ; `tests/test_benchmark.py`.
  - Branché (après fusion de #111, autorisé par #103) : `extract_one` écrit `rapport.positions` (None si
    l'extraction échoue ou pour un Word) ; `depot._reset` les remet à None (re-dépôt, relance). Tests : PDF
    texte → positions remplies ; Word → None ; reprise → positions remplacées.
  - Reste : rien sur #103. Les valeurs sans zone (surtout codes mal lus sur scan) sont classées « douteuses »
    par la confiance par champ (#104).
- 10 déc — **Scans plus rapides, sans perte** (issue #109, branche `extraction/issue-109-scans-rapides`).
  - Changé dans `pdftext._ocr_page` : 1) image donnée à tesseract en **TIFF non compressé**, écrite une
    fois par image (avant : PNG compressé par pytesseract à chaque lecture) ; 2) page **en un seul canal
    gris** quand tous ses pixels sont gris (R = G = B, cas des scans noir et blanc ; une page en couleur
    reste en RVB) : mêmes pixels, même sortie tesseract, ~25 % de calcul tesseract en moins ; 3) les
    **3 lectures en parallèle** (fils + processus tesseract), réglage `DIAGBASE_OCR_LECTURES_PARALLELES`
    (1 à 3), défaut = nombre de CPU utilisables, plafonné à 3 (un worker traite un rapport à la fois, et
    `OMP_THREAD_LIMIT=1` reste) ; 4) `erase_rules` : `MinFilter(3)` remplacé par 4 `ImageChops.darker`
    sur l'image décalée d'un pixel (pixels identiques, ~3× plus rapide). `_ink_runs` est déjà une
    expression régulière par rangée (≈ 0,04 s) : réécriture sur toute l'image essayée, pas plus rapide,
    retirée.
  - **Sans perte, par construction** : texte OCR **et** mots/positions identiques à l'octet près à main
    (graines 42 n=200, 1, 2, 3 n=300 : 110 scans). Donc mêmes champs, verdicts, alertes « verdict
    illisible » et positions. Graine 42 (verdicts, scans) : 684/692 champs exacts (98,8 %), 95/95
    verdicts, 0 faux.
  - Mesure (`/tmp/m109`, hors dépôt ; machine partagée 2 CPU, chargée par d'autres tâches, donc bruitée ;
    temps par page scannée, mur / CPU) :

    | Graine (scans) | Avant (main) | Après, lectures en série | Après, en parallèle (2 CPU) |
    |---|---|---|---|
    | 42 (20) | 2,69 / 2,64 s | 1,86 / 1,85 s | 1,64 / 1,85 s |
    | 1 (30) | 2,63 / 2,61 s | 1,73 / 1,73 s | 1,59 / 1,72 s |
    | 2 (30) | 3,00 / 2,93 s | 1,90 / 2,00 s | 1,85 / 2,17 s |
    | 3 (30) | 2,90 / 2,88 s | — | 1,22 / 1,92 s |

    Calcul (CPU, ce qui coûte en hébergement) : **−31 %** (×1,45). Temps d'attente : ×1,45 sur 1 CPU,
    ×1,6 à ×2,4 sur 2 CPU selon la charge (×2,4 quand la machine était libre) ; avec 3 CPU libres, les
    3 lectures se recouvrent entièrement.
  - **Piste 1 écartée (lectures conditionnelles)**, mesurée sur 50 scans (graines 42 et 1) : la 3e lecture
    change le texte de 32 pages, la lecture psm 6 de 9 ; aucun seuil de confiance tesseract ne les isole
    (une page à 92,6 % de confiance moyenne et 2 mots < 60 % a besoin de la 3e lecture). Sauter une
    lecture changerait le texte : contraire à « aucune perte ». Écarté aussi : `tessedit_do_invert=0`
    (plus rapide mais change la sortie), BMP (change la sortie).
  - Tests : `tests/extraction/test_ocr_rapide.py` (filtre minimum = `MinFilter(3)` sur images aléatoires,
    page grise / en couleur, réglage, 3 lectures sur TIFF non compressés en série et en parallèle sans
    tesseract ; scan généré lu avant/après : texte et mots identiques, si tesseract fra).
  - Reste : objectif ×2 atteint sur le temps d'attente avec ≥ 2 CPU libres, pas sur le calcul (×1,45) :
    le reste est le travail de tesseract lui-même, qu'on ne peut réduire qu'en lisant moins (perte).

### Liasses scannées (#118)
- 10 déc — **Découpage au dépôt d'une liasse scannée** (issue #118, branche
  `extraction/issue-118-liasses-scannees`).
  - `decoupage.lire_pour_decoupage(path) -> LectureDecoupage` (texte de chaque page, `nb_pages`,
    `pages_ocr`, `duree_ocr`, `alertes`) : pages avec couche texte lues comme `extract_text` ; page sans
    couche texte (< 40 caractères) → OCR du **haut de la page seulement** (`HEAD_FRACTION = 0,3`), une seule
    lecture tesseract psm 4, pages lues en parallèle (`parallel_reads()`, même réglage que #109).
    `pdftext.render_page_heads` (ne rend que le bandeau, en gris, **dans un seul fil** : pdfium n'est pas
    sûr en multi-fils, mesuré : erreurs « Data format error » sinon) et `pdftext.ocr_head`.
  - Branchement (autorisé par le chef dans #118) : `depot._split` appelle `lire_pour_decoupage` puis
    `decouper_pages` (règles de #106 inchangées, donc aucune page de diagnostic perdue) et logue le temps
    d'OCR. PDF texte : aucun OCR, même découpage qu'avant (testé). PDF d'une page : aucun OCR. Sans
    tesseract, page illisible ou rendu impossible : pages vides → un seul rapport, comme avant.
  - Choix de 0,3 : les 4 lignes de tête de toutes les mises en page du générateur finissent avant 21 % de
    la hauteur (page de garde comprise) ; mesuré : 0,22 → 4 segments faux sur 407, 0,15 → 26 sur 214.
  - Mesure (`/tmp/m118`, hors dépôt ; liasses `--liasses` du générateur passées par `demo/scan.py`,
    graines 42 (6), 1, 2, 3 (60 chacune)) : **186/186 liasses et 649/649 segments exacts** (type +
    pages). Temps ajouté (machine partagée 2 CPU) : 0,19 s par page scannée en parallèle (0,87 s par
    liasse en moyenne), 0,33 s en série ; soit ~28 % d'une lecture OCR complète d'une page (1,37 s ici),
    qui reste faite ensuite par l'extraction.
  - Tests : `tests/extraction/test_liasses_scannees.py` (faux OCR : pages lues, PDF mixte, ordre en
    parallèle, pannes, dépôt ; avec tesseract fra : 6 liasses scannées découpées exactement, dépôt,
    diagnostic scanné seul ou suivi d'une annexe = un rapport).
  - Limite : un intitulé plus bas que 30 % de la page (scan bruité, autre mise en page) n'est pas vu :
    la page rejoint le segment d'avant (rien perdu, mais deux diagnostics peuvent rester ensemble). Les
    rapports du générateur tiennent sur 1 page.

### Lecture Docling des scans (#108)
- 10 déc — **Docling en option** (issue #108, branche `extraction/issue-108-docling`). Décisions du chef
  (dans #108) : extra `.[layout]`, jamais requis ; réglage `DIAGBASE_LECTURE_SCAN=tesseract|docling|meilleure`
  (défaut `tesseract`) ; pas dans l'image Docker ; adoption à décider avec Alexandre si le gain est net.
  - `diagbase/extraction/lecture_docling.py` : convertisseur Docling (OCR pleine page par tesseract en ligne
    de commande, `fra`, 300 dpi ; tableaux TableFormer ; modèles chargés une fois par processus) ;
    `items_to_page` transforme le document Docling au format du reste de l'extraction (un paragraphe = une
    ligne, en-têtes et pieds de page compris ; tableau = `cellule | cellule`, fusion horizontale écrite une
    fois, fusion verticale = cellule vide). Positions (#103) : **une boîte par paragraphe ou par cellule**
    (Docling ne donne pas les mots) ; la zone d'une valeur est découpée au prorata des caractères → plus
    grossière que tesseract, jamais vide. Appel Docling sous `with PDFIUM:`.
  - `pdftext._read_scanned_page` : `docling` → Docling, repli tesseract (journalisé, sans alerte) si absent
    ou en échec ; `meilleure` → les deux, page par page, celle qui donne le plus de champs (`reading_score` :
    paires « libellé : valeur » + lignes de tableau), égalité → tesseract. Compteur `readings_used` (pages
    réellement lues par chaque lecture, pour la mesure). Cache du texte : `…texte.ocr-fra-docling.json`
    (nom inchangé pour tesseract).
  - Mesure : `python -m diagbase.extraction.mesure_lecture --n 200 --seed 42 --max 20 --degrades`
    (sortie `var/mesure_lecture/`). Scans dégradés générés à partir des 20 scans : rotation 2–3,5°, bruit
    (flou + 12 000 taches), basse résolution (120 dpi), à tour de rôle.
  - **Docling non mesuré** : installation OK (`uv pip install docling` : 29 s, **5,9 Go** dont torch CUDA
    1,2 Go + nvidia 3,0 Go + triton 1 Go ; torch CPU seul non testable, download.pytorch.org refusé) mais
    **téléchargement des modèles refusé** (huggingface.co bloqué par le réseau de la session). La mesure
    s'arrête proprement (« Docling inutilisable : 403 … ») au lieu de compter le repli tesseract.
  - Référence tesseract (main, 2 CPU partagés) — scans du benchmark : 684/692 champs (98,8 %), 0 verdict
    faux, 1,2 s/page, 96 % des valeurs localisées. Scans dégradés : rotation 176/246 (71,5 %), **3 verdicts
    faux** ; bruit 118/270 (43,7 %), 0 ; basse résolution 164/176 (93,2 %), **1 verdict inventé** → **issue #123**
    ouverte (objectif « zéro verdict faux » non tenu sur scans dégradés).
  - Pour mesurer Docling : autoriser `huggingface.co` (modèles ~ quelques centaines de Mo, une fois), puis
    `uv pip install -e ".[dev,layout]"` et la commande ci-dessus avec `--lectures tesseract,docling,meilleure`
    (~ moins de 20 min) ; test réel : `DIAGBASE_TEST_DOCLING=1 pytest -m docling`.
  - Tests : `tests/extraction/test_lecture_docling.py` (faux document Docling, choix de la lecture, replis,
    cache, localisation, outil de mesure ; vrais types `docling_core` marqués `docling`, sautés sans l'extra).

### Scans abîmés (#123)
- 10 déc — **Zéro verdict faux sur les scans abîmés** (issue #123, branche
  `extraction/issue-123-verdicts-scans-abimes`, **PR #125**, en attente de relecture). Décision du chef (dans #123) : options 1 et 2 —
  corriger à la source quand c'est sûr, sinon verdict vidé + alerte « verdict illisible » ; jeux abîmés
  ajoutés au benchmark officiel (autorisation écrite pour `diagbase/benchmark.py`,
  `scripts/benchmark.py`, `tests/test_benchmark.py`, `docs/resultats.md`).
  - Cause (rotation) : sur une page penchée de 2 à 3,5°, le verdict à droite d'une ligne arrive à la
    hauteur du code de la ligne suivante (13 pt entre deux lignes, ~20 pt de dérive sur la largeur du
    tableau) ; deux des trois lectures tesseract (psm 4, sans traits) recollaient alors le mauvais verdict.
  - **À la source** : `pdftext.deskew` redresse la page avant l'OCR quand elle penche de plus de
    1,5° (`DESKEW_MIN_DEG`) ; angle mesuré par profil de projection (Pillow seul, ±6°, pas de 0,5° puis
    0,1° et 0,05°). Les scans du générateur (±0,9°) ne sont jamais tournés : texte identique à avant.
    `unrotate_words` remet les boîtes des mots sur la page d'origine (localisation #103). Coût : 0,05 à 0,15 s
    par page droite, ~0,2 s par page penchée.
  - **Filet** (scans seulement) : code à 3 caractères ambigu (« EOl1 » = E01 ou E11) → illisible ;
    même code lu deux fois avec deux verdicts (`clear_contradictions`, points et risques ; relectures d'un
    risque sur une ligne à part via `_rereads`) → verdict vidé + alerte ; zone sismique / radon à
    plusieurs chiffres (« 2 ‘ 3 ») → vidé + alerte ; ligne illisible au-dessus de la ligne
    « Localisation : … » du premier point désormais signalée. Correction sûre : négation collée à de la
    ponctuation (« “NON EXPOSÉ », « NON -EXPOSÉ ») lue « non exposé » (elle donnait « exposé »).
  - Mesure (`mesure_lecture --n 200 --max 20 --degrades`, `/tmp/m123`, hors dépôt) — verdicts faux
    avant → après : graine 42 : 4 → 0 ; 1 : 0 → 0 ; 2 : 1 → 0 ; 3 : 0 → 0 ; 4 : 2 → 0 (dont 1 sur les
    scans du benchmark : zone 4 lue 5) ; 5 : 1 → 0. Champs exacts des scans du benchmark **inchangés**
    sur les 6 graines (42 : 684/692, 98,8 %) ; valeurs localisées inchangées. Rotation : 71,5 → 98,0 %
    (42), 62,7 → 92,2 (1), 75,7 → 98,2 (2), 77,4 → 94,2 (3), 85,7 → 96,9 (4), 76,4 → 97,2 (5).
  - Benchmark : section « 8. Scans abîmés » (`--scans-abimes 20` par défaut, 0 = aucune) : par jeu,
    champs exacts, verdicts faux, verdicts en revue ; ligne « Verdicts faux (scans abîmés) » dans
    « En bref ». `docs/resultats.md` régénéré : seuls la durée et la nouvelle section changent.
  - Tests : `tests/extraction/test_scans_abimes.py` (+ `data/ocr_scans_abimes.json`, sorties tesseract
    figées ; un scan penché lu pour de vrai si tesseract fra) ; `tests/test_benchmark.py`.
  - Reste : le jeu **bruit** reste faible (38 à 63 % des champs, 0 verdict faux) : tesseract lit mal
    les taches denses (lignes coupées, « 12.2 » pour le radon) ; une ligne de risque sans verdict lisible
    et sans alerte peut manquer (pas un verdict faux, mais pas en revue non plus) → à proposer en issue.

### Verdicts manquants sans alerte (#126)
- 11 déc — **Plus aucune ligne de risque ou de point de contrôle perdue sans alerte sur les scans**
  (issue #126, branche `extraction/issue-126-verdicts-manquants`, **PR #127**, en attente de relecture).
  - Mesure ajoutée : colonne « Verdicts manquants sans alerte » de `mesure_lecture`
    (`silent_misses` : verdict attendu absent de la sortie et qu'aucune alerte « verdict illisible »
    ne couvre ; un document de type non reconnu part déjà en revue, il n'est pas compté).
  - `heuristique.unread_rows` (scans seulement, `ocr=True` ; couche texte inchangée, vérifiée sur
    3 graines × ~180 PDF texte) : code lu après n'importe quelle ponctuation ou une première cellule
    de taches (« | RO2 | », « . RO6 », « cs u : D | RO3 ») ; ligne codée partout dans la page, même
    au-dessus de la première ligne lue, avec un seul mot (« RO4 roux de ») ; suites entières de lignes
    du tableau au-dessus et au-dessous des lignes lues (codées, ou finissant par un verdict y compris
    court « Non », « Oui », « C », « A », « NV », ou commençant par un code abîmé « RO ») ; lignes
    sous un en-tête mal lu (« Libellé », « Code » seul, légende « C = conforme ») ; tableau dont
    aucune ligne n'est lue mais dont l'en-tête est vu. Ligne codée → point/risque gardé, verdict vide
    + alerte ; ligne sans code → alerte `[illisible]`. Jamais de verdict deviné.
  - `_merge_wrapped` ne colle plus une puce codée dont le tiret est mal lu (« . — G07 - … ») à la
    puce d'avant (elle était perdue) ; puce OCR finissant par « : » (« conforme... : ») lue.
  - Mesure avant → après (textes OCR figés des 6 graines 42, 1–5, scans du benchmark + 3 jeux
    abîmés, `/tmp/m126`, hors dépôt) : **lignes manquantes sans alerte 28 → 0** ; verdicts faux
    0 → 0 partout ; champs exacts des scans du benchmark identiques sauf graine 3 : 536 → 539
    (lignes R03/R07 désormais gardées avec code et libellé) ; verdicts en revue des scans du
    benchmark 4 → 5 au total. Bruit : champs exacts 38–63 % → 39–63 % (+1 à +9 champs par graine).
  - **Découpage des liasses penchées** : `decoupage.lire_pour_decoupage` redresse le haut de page
    (`pdftext.deskew`, même seuil 1,5° que #123) avant l'OCR. Liasses du générateur passées par
    `degrade_scan(rotation)` (2–3,5°) : graines 1+2 (80 liasses) **37/80 → 80/80**, segments
    168/267 → 267/267 ; graine 3 (40) 21/40 → 40/40, 103/152 → 152/152. Liasses scannées droites
    (#118, graine 4, 60) : 60/60 avant et après. Coût : 0,22 → 0,31 s par page penchée, 0,24 s par
    page droite. Aucun changement dans `pipeline/depot.py`.
  - Tests : `tests/extraction/test_verdicts_manquants.py` (lignes tirées des scans mesurés, couche
    texte inchangée, compteur `silent_misses`, redressement avant lecture, 3 liasses penchées
    découpées exactement avec tesseract fra) ; `test_scans_abimes.py` adapté (R02 désormais gardé
    vide + alerte).
  - Reste (hors périmètre de #126, à proposer en issue) : verdicts **scalaires** manquants sans
    alerte (25 sur les 6 graines : surtout `presence_plomb` des CREP rédigés, puis classes DPE,
    `presence_termites`, radon) et **matériaux amiante** (2, bruit graine 5). Jeu bruit toujours
    faible (piste sûre non trouvée).

### Verdicts d'un seul champ (#128)
- 17 déc — **Plus aucun verdict perdu sans alerte sur les scans mesurés** (issue #128, branche
  `extraction/issue-128-verdicts-simples`, **PR #163**, en attente de relecture). Même règle que #126 : champ
  annoncé (libellé lu) mais valeur illisible → valeur vide + alerte « verdict illisible » ; lecture
  seulement quand la ligne ne laisse aucun doute. Tout est réservé aux scans (`ocr=True`).
  - `heuristique.unread_scalars` : pour chaque verdict simple vide (classes DPE, présence amiante /
    plomb / termites, zone sismique, radon), cherche son libellé dans le texte replié, même abîmé
    (« El. én », « CL GES », « Étiquètte climat », « Redon », « classe : énergie » coupé par un saut de
    ligne) → alerte `verdict illisible : resultat.<champ> (lu « ligne »)`, jamais doublée.
  - Lectures sûres : seuil plomb à libellé abîmé (« … mg/em? | Non », « (1 ma/cm?) NON ») lu quand
    « oui » / « non » est le **seul** et **dernier** mot de la ligne (« Qui » ou deux réponses → alerte) ;
    conclusion termites précédée de taches (« _ABSENCE DE TERMITES »).
  - Puces de matériaux amiante dont le tiret ou le séparateur est perdu (« ee Mastic de vitrage -
    Toiture: absence d amiante. ») → alerte `materiaux[illisible]` (la conclusion n'est jamais prise
    pour un matériau).
  - La colonne « Verdicts manquants sans alerte » de `mesure_lecture` comptait déjà les champs
    simples (`audit_verdicts` les met dans `vides`) : rien à étendre.
  - Mesure avant → après (textes OCR figés des 6 graines 42, 1–5 — scans du benchmark + 3 jeux
    abîmés —, mêmes fonctions que `mesure_lecture`, `/tmp/m128`, hors dépôt) : **verdicts manquants
    sans alerte 25 → 0** (23 champs simples + 2 matériaux) ; verdicts faux 0 → 0 partout ; champs
    exacts des scans du benchmark : 42, 1, 4, 5 inchangés, graine 2 570 → 571, graine 3 539 → 541
    (seuil plomb lu) ; jeux abîmés : rotation (1) 200 → 201, basse résolution (2) 134 → 135, bruit
    (2) 124 → 125, bruit (3) 137 → 139, aucun en baisse. PDF texte (3 graines, 540 documents) :
    sorties identiques octet pour octet. Empreintes (`tests.qualite.empreintes`) : **identiques**,
    aucune régénération.
  - Tests : `tests/extraction/test_verdicts_scalaires.py` (lignes tirées des scans mesurés) ;
    `test_verdicts_manquants.py` adapté (« Sism: 1 Redon: 1 » donne désormais 2 alertes de plus).
  - Reste : jeu bruit toujours faible en champs exacts (39–63 %) ; une alerte n'apparaît que si le
    libellé est au moins reconnaissable (texte entièrement illisible → le score de qualité seul).

### P1-3a — Schémas, consignes de prompt et détection derrière le contrat (#140)
- 17 déc — branche `extraction/issue-140-p1-3a-schemas-prompts`, PR en attente de relecture. Aucun
  changement de comportement : empreintes identiques, benchmark identique à `main` hors ligne de date
  (le 13 → 17 « verdicts en revue » du jeu bruit vient déjà de #163, `main` donne aussi 17), aucune
  assertion modifiée.
  - `extraction/champs.py` (module feuille) : `Strict`, `vocabulary`, `AUTRE_RE`, `Nombre`, `DateFr`,
    `Mesure`, `StructureError`, `loads_tolerant` ; `extraction/schemas.py` les ré-exporte.
  - `parse_extraction` et `json_schema_for` lisent le schéma par `all_types()` (code `str` ou énumération).
  - `prompts.py` : gabarit commun des 7 règles + `system_prompt(spec)` ; le domaine porte `INTRO`,
    `DEDUCTION_EXAMPLES` (règle 2), `VERDICT_EXAMPLES` (règle 6) et `INSTRUCTIONS` (par code `str`).
    `build_messages(texte, code: str)`. `SYSTEM_PROMPT` et `TYPE_INSTRUCTIONS` restent disponibles
    (construits à la demande, `__getattr__` du module) jusqu'à P1-10.
  - Détection : motifs (`RULES`) et exclusions (`EXCLUDED`) dans `domaines/immobilier/extraction.py` ;
    `detection.code_scores / title_codes / detect_code` en codes `str` sur les motifs de tous les
    domaines ; `detect_type`, `type_scores`, `title_types` donnent encore l'énumération. `decoupage`
    travaille en codes `str` (les `Segment` gardent l'énumération : pipeline et tests lisent `.value`).
    Fournisseurs : `extract(texte, code: str, …)`, le mock appelle `read_mock` du domaine. `service`
    inchangé (les faux fournisseurs des tests lisent `code.value`).
  - Décisions (points ouverts du P1-1) : deux champs d'exemples dans `ExtractionSpec`
    (`deduction_examples`, règle 2 ; `verdict_examples`, règle 6). `Domain.verdicts` = verdicts à
    vocabulaire (5) ; les niveaux `zone_sismicite`, `potentiel_radon` vont dans le nouveau champ
    `ExtractionSpec.audited_levels` ; verdicts + niveaux = `SCALAR_VERDICTS` de l'audit (testé).
  - Règle d'import : `champs`, `schemas`, `prompts`, `detection` ne chargent jamais le registre à leur
    chargement (registre lu dans les fonctions) ; chaque module de `diagbase/` s'importe seul (vérifié).
  - **Non fait : déplacement des modèles Pydantic immobiliers** vers `immobilier/schemas.py` : cycle
    d'import mesuré (registre → `immobilier/versement.py` → `pipeline.versement` → modèles) →
    **issue #167** (option recommandée : une ligne d'import différé dans `immobilier/versement.py`).
  - Tests : `tests/extraction/test_domaine_extraction.py`.
  - Note : `mypy` 2.3.1 local signale `nlsql/dictionary.py:68` (déjà sur `main`, hors de mes fichiers).
  - Prochaine étape : #167 selon la réponse du chef, puis P1-3b.

### P1-3b — Lecteur mock coupé en générique / immobilier (#142)
- 18 déc — branche `extraction/issue-142-p1-3b-lecteur-mock`. Aucun changement de comportement :
  empreintes identiques, benchmark identique à `main` (hors ligne « Généré le » et durée du premier
  passage), aucune assertion modifiée.
  - `extraction/lecture_mock.py` (générique, n'importe que `normalisation`) : dates, mesures,
    nettoyage OCR, codes et lignes de grille, `Document(texte, labels, compact_only)`, règles des scans
    paramétrées (`clear_unreadable_verdicts(resultat, scalars, lists)`, `clear_contradictions(resultat,
    unique_key_lists)`, `unread_scalars(doc, resultat, alertes, announced_by)`), et `read(texte, code,
    ocr)` qui appelle `read_mock` du domaine du type (registre lu dans la fonction). Le fournisseur mock
    passe par `read`.
  - `domaines/immobilier/extraction.py` : tout le lecteur immobilier déplacé tel quel (`LABELS`,
    `COMPACT_ONLY`, lecteurs par type, `extract`), `Document` = sous-classe liée à `LABELS`,
    `VERDICT_SCALARS` / `VERDICT_LISTS` lus dans `types.py` (`VERDICTS`, `LISTS`), `UNIQUE_KEY_LISTS`
    et `SCALAR_ANNOUNCED` du domaine ; `FIELD_LABELS` et `VOCABULARY` y arrivent depuis `localisation`.
    Les modèles Pydantic restent dans `extraction/schemas.py` (#167).
  - `heuristique.py` : ré-exporte les noms génériques, et les noms immobiliers à la demande
    (`__getattr__`, comme `prompts.py`) jusqu'à P1-10.
  - `localisation` : tables du domaine du type (`_tables`), de tous les domaines si le type manque ;
    `LIST_KEYS`, `FIELD_LABELS`, `VOCABULARY` restent accessibles (à la demande).
  - `extraction/verdicts` : `scalar_verdicts()` et `list_verdicts()` sur tous les domaines ;
    `SCALAR_VERDICTS` / `LIST_VERDICTS` à la demande.
  - Règle d'import : `lecture_mock`, `heuristique`, `localisation`, `verdicts` ne chargent pas le
    registre à leur chargement (testé) ; chaque module de `diagbase/` s'importe seul (vérifié).
  - Reste propre à l'immobilier dans le cœur (pas de champ du contrat) : `EXTRA_LABELS`, `PHRASES`,
    `SELF_EVIDENT`, `VOCABULARY_FIELDS` (localisation), le cas `materiaux` (audit), « Observation : »
    et « Document fictif » (`_merge_wrapped`) → **issue #172** (option recommandée : champs
    facultatifs dans `ExtractionSpec` au début de la phase 2).
  - Fichier d'une autre équipe : aucun. Le commentaire de `immobilier/types.py` (Données) qui
    annonce « until it reads them here (P1-3b) » est désormais vrai mais non mis à jour.
  - Tests : `tests/extraction/test_lecture_mock.py`.
  - Prochaine étape : relecture de la PR, puis #172 selon la réponse du chef.

### #172 — Tables de localisation et autres couplages à l'immobilier sortis du cœur
- 19 déc — branche `extraction/issue-172-tables-localisation`. Décision du chef : option A (champs facultatifs
  d'`ExtractionSpec`, vides par défaut : les vitrines n'ont rien à fournir). Aucun changement de comportement :
  empreintes identiques, benchmark identique à `main`, aucune assertion modifiée.
  - Nouveaux champs : `compact_labels`, `wrap_continuations`, `wrap_stops` (lecteur mock), `extra_labels`,
    `verdict_phrases`, `self_evident`, `vocabulary_fields`, `negatable_values` (localisation ; le « PRESENCE »
    en dur devant `NEGATED` était aussi immobilier), `glued_fields` (audit : `{"materiaux": "localisation"}` au
    lieu du cas `materiaux` ; forme `dict` plutôt que `paired_by_label: tuple`, car le champ collé est
    lui aussi propre au domaine). Les tables vivent dans `domaines/immobilier/extraction.py`.
  - `lecture_mock.Document` reçoit `wrap_continuations` / `wrap_stops` (« Observation : », « Document fictif ») ;
    `lecture_mock.reading_document(texte)` lit avec les conventions de tous les domaines : `pdftext`
    (`reading_score`, choix de la lecture OCR) n'importe plus le `Document` immobilier.
  - Codes `str` à l'intérieur : `service` (détection par `detect_code`, type forcé validé par `all_types()`),
    `decoupage`, `mesure_reelle`. L'énumération ne sort que par `detection.type_member` (bords : `detect_type`,
    `type_scores`, `title_types`, `Segment.type`, type passé au fournisseur car les faux fournisseurs des tests
    lisent `.value`). `decoupage` et `service` ne chargent plus le registre à leur chargement (testé).
  - Fichier d'une autre équipe : `demo/docx_render.py` (Données) lit encore `LABELS` → **issue #186**.
  - Reste dans le cœur : `clean_ocr` « CI. » → « Cl. » (correction OCR inoffensive) ; les générateurs immobiliers
    appelés par les `main()` des mesures (`verdicts`, `mesure_lecture`, `mesure_reelle`).
  - `docs/domaines.md` §2.2 et bilan §3.1 mis à jour (mandat du chef).
  - Tests : `tests/extraction/test_tables_domaine.py`.
  - Prochaine étape : relecture de la PR ; attention au conflit possible avec #183 (lecteur de lignes codées
    remonté dans `lecture_mock.py`).

### #197 — Mesure courte dont l'unité commence par un symbole
- 22 déc — branche `extraction/issue-197-localisation-symbole`, option 1 de l'issue. Dans `_search_for`, une
  mesure courte (au plus 2 chiffres) n'était cherchée qu'avec `nombre\s*unité` ; le motif de l'unité ne garde
  que lettres et chiffres (« €/mois » → « mois »), donc « 40,00 €/mois » n'était jamais trouvé. Le séparateur
  est désormais `SEP` (tout sauf lettres et chiffres), comme entre les mots d'un texte.
  - Mesures (seed 42) : baux n=30, `charges` 0 % → 100 % (26 valeurs), localisation globale 95,0 % → 100 %
    (texte) et 95,2 % → 100 % (scans) ; factures n=30, contrôle technique n=30 et immobilier n=200 (+10 liasses,
    20 scans abîmés) identiques (`scripts/compare_resultats.py`). Empreintes identiques.
  - Tests : `tests/extraction/test_localisation.py` (mesure à symbole encadrée ; « 40 » sans unité toujours
    non localisé).
  - Prochaine étape : relecture de la PR.

### #217 — Double lecture des champs critiques
- 23 déc — branche `extraction/issue-217-double-lecture`. Fonctionnalité globale (les 4 domaines), désactivée par
  défaut (`DIAGBASE_DOUBLE_LECTURE=false`) : empreintes identiques, benchmark sans l'option identique à `main`.
  - `ExtractionSpec.critical_fields` (facultatif, vide par défaut) : immobilier = verdicts et classes (dont les
    listes `points_controle`, `materiaux`, `risques`, verdict de chaque ligne apparié par sa clé) ; factures =
    totaux HT/TVA/TTC et échéance ; contrôles techniques = verdict et défaillances (gravité) ; baux = loyer,
    dépôt de garantie, durée. Carrez : rien.
  - `extraction/double_lecture.py` : seconde lecture des seuls champs critiques. litellm : consigne ciblée
    (consigne du type + schéma de chaque champ), pages dans l'ordre inverse, modèle
    `DIAGBASE_LLM_MODEL_SECONDE_LECTURE` (vide = celui de l'extraction). Mock : texte de chaque page reconstruit
    à partir des boîtes de mots (regroupement géométrique simple, pas celui de l'OCR), pages inversées, relu par
    le lecteur mock ; identique sur un PDF texte, peut diverger sur un scan penché ou abîmé. Comparaison
    normalisée (casse, accents, nombres, mesure = valeur + unité). Accord : rien ne change. Désaccord : le champ
    est **vidé** (jamais de choix entre les deux lectures, comme un verdict illisible, #15) et l'alerte
    `lectures en désaccord : <champ> (1re lecture « … », 2de lecture « … »)` est levée ; zones des deux lectures
    dans `positions` sous `<champ>#1` / `<champ>#2`. Seconde lecture en échec : tous les champs critiques lus
    partent en revue (on ne confirme rien).
  - Coût : `ExtractionOutcome.appels_ia` (2 avec l'option), jetons et coût de la seconde lecture ajoutés.
  - Mesure : `python -m diagbase.extraction.mesure_double_lecture --travail <dossier du benchmark>` (valeurs
    fausses de la 1re lecture évitées / laissées, fausses alertes, documents en désaccord, appels et jetons).
  - Fichiers d'autres équipes (mandat du chef dans la tâche) : `config.py` (Chef : deux réglages),
    `quality/verdicts.py` + `quality/libelles.py` (Contrôle : l'alerte bloque comme un verdict illisible, même
    levée : champ rempli ou validation forcée), `review/service.py` (Contrôle : motif du tri par cause).
    API : aucun changement de schéma (OpenAPI inchangé) — l'écran de revue reçoit déjà les deux lectures dans
    `erreurs_bloquantes` et leurs zones dans `positions` ; les montrer côte à côte dans `web/` reste à faire.
  - Tests : `tests/extraction/test_double_lecture.py`.
  - Benchmark (mock, `--n 200 --seed 42 --liasses 10 --scans-abimes 20`) : sans l'option identique à `main` ; avec,
    documents en plus en revue : immobilier +8, factures +1, baux +1, contrôles techniques +2 ; jetons +30 à +55 %.
    Valeurs fausses évitées : 0 (le mock ne laisse aucune valeur critique fausse sur ce jeu ; toutes les
    divergences viennent de scans) → à mesurer avec un vrai modèle.
  - Prochaine étape : relecture de la PR ; issue Interface pour montrer les deux lectures côte à côte.
