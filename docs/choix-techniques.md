# Choix techniques et compromis

Ce document explique les décisions qui ne vont pas de soi. Principe directeur de la
spécification : la donnée est réglementaire, **la fiabilité prime sur la vitesse**.

## Pourquoi deux compteurs de reprise

Un rapport peut échouer pour deux raisons très différentes :

- **la structure** (`retry_structure`) : la réponse de l'IA n'est pas un JSON exploitable
  (tronquée, entourée de prose, champ hors schéma). Relancer a de vraies chances de marcher ;
- **les données** (`retry_donnees`) : le JSON est valide mais le contenu est incohérent ou en
  désaccord avec la référence. Relancer marche rarement : c'est souvent le document ou la
  référence qui pose problème.

Un compteur unique enverrait en revue des rapports encore réparables (trois JSON tronqués) ou
gaspillerait des appels sur des rapports qui ne changeront pas. Chacun est plafonné à 3 ; un
rapport peut donc être tenté jusqu'à 6 fois, puis il part en revue avec sa cause.

Compromis assumé : en mode mock, l'extraction est déterministe et les reprises « données »
reproduisent le même résultat. Elles sont gardées (et comptées dans le coût du benchmark)
parce qu'avec un vrai modèle la température augmente légèrement à chaque reprise.

Un rapport **déjà revu par un humain** qui échoue de nouveau ne repart jamais en extraction :
cela effacerait les corrections. Il revient en revue.

Une panne de l'IA (exception réseau) est comptée comme une sortie inexploitable, donc comme une
reprise de structure : cela borne les appels et garde la machine à états de la spécification.
Le prix est qu'une panne longue envoie le rapport en revue ; le relecteur le relance.

## Pourquoi des alias plutôt que des corrections

Un cabinet qui écrit toujours son nom d'une certaine façon, une ville toujours abrégée : ce
sont des erreurs **systématiques**. Corriger chaque rapport à la main coûte une intervention
par rapport ; mémoriser l'équivalence une fois coûte une intervention par variante.

- Les alias sont appliqués **des deux côtés** de la comparaison : à la valeur extraite (au
  parsing) et à la valeur de la référence (au contrôle). « Garder le document et corriger la
  référence » crée donc un alias de la variante de la *référence* vers la valeur du document ;
  il n'écrit jamais une valeur sur elle-même.
- Ils sont résolus de façon **transitive** (A → B puis B → C donne A → C) et les **cycles sont
  refusés**.
- Seuls les champs d'identité acceptent un alias (`ALIAS_FIELDS`) : jamais un résultat, une
  classe ou un nombre.
- La normalisation de comparaison est volontairement **conservatrice** (casse, accents,
  ponctuation) : regrouper trop largement propagerait une erreur dans toute la base.
- Mesure (benchmark) : sur 200 PDF, 65 rapports en revue sans apprentissage, **13** ouverts
  par le relecteur une fois les alias appris, soit 52 interventions économisées.

## Pourquoi un désaccord d'identité est bloquant

Une variante du nom du diagnostiqueur ne coûte que quelques points de score : sans règle
supplémentaire, le rapport passerait le seuil et la base garderait deux écritures du même
cabinet. Un désaccord sur un champ d'identité (diagnostiqueur, ville, adresse, cadastre) est
donc une **erreur bloquante à arbitrer**. C'est ce qui alimente la revue qui apprend.

## Pourquoi le SQL généré est en lecture seule, sur une vue

Le SQL vient d'un modèle de langage : il faut le traiter comme une entrée hostile. Les
défenses sont empilées, chacune suffisante en cas d'échec d'une autre :

1. **analyse syntaxique** (sqlglot), pas d'expressions régulières : une seule instruction,
   `SELECT` uniquement (UNION de SELECT accepté), refus de `INTO`, `FOR UPDATE`, des fonctions
   système (`pg_sleep`, lecture de fichiers…), des schémas système ; commentaires neutralisés ;
2. **une seule relation** lisible : la vue `v_diagnostics_complets` (les CTE ne peuvent lire
   qu'elle) ; `LIMIT` imposé ;
3. **un rôle PostgreSQL** `diagbase_lecture` qui n'a que `SELECT` sur la vue, transaction en
   lecture seule et `statement_timeout`. En SQLite, le fichier est ouvert en `mode=ro` avec
   un délai maximal ;
4. le mode expert construit son SQL **côté serveur**, valeurs passées en littéraux échappés,
   et passe par le même garde-fou.

Une vue plutôt qu'une table copiée : une valeur se corrige à un seul endroit, la vue est
toujours à jour. Un champ vide dans un résultat signifie « non renseigné dans le rapport » ;
la complétude est affichée au-dessus du tableau.

### Variantes d'écriture : proposées, jamais appliquées en silence

Élargir silencieusement un filtre (« Saint-Valbrune » → aussi « St-Valbrune ») rend un résultat
incomparable ; ne pas le faire le rend partiel. Le service **propose** les écritures voisines
trouvées dans le dictionnaire, avec leur nombre de lignes ; le lecteur choisit. Une liste vide
(« exactement ce que j'ai écrit ») est distincte de l'absence de choix (suggestions affichées).
Rejouer une question rejoue le **SQL conservé**, sans l'IA : le résultat reste comparable.

## Qualité « fail-closed »

- Base de référence vide ou non chargée : erreur bloquante, jamais un score parfait.
- Un critère sans aucun contrôle applicable est **non applicable** et le score est
  renormalisé ; il ne rapporte jamais tout son poids gratuitement.
- Un champ comparé seulement si les deux côtés sont renseignés.
- Les poids totalisent 100 : vérifié au démarrage (l'application refuse de démarrer sinon) et
  par un test.
- Le seuil réglable en administration est borné (40 à 100) et chaque changement est journalisé.

## Validité inconnue ≠ valide

Un amiante dont la conclusion est illisible n'a pas de date de validité : ce n'est pas une
validité « illimitée ». La colonne `validite_illimitee` distingue les deux, et la vue renvoie
`est_valide = NULL` (inconnu) dans ce cas.

## Versement : clés d'identité, re-versement sans doublon

- Bien : adresse normalisée + code postal + lot. Les valeurs sentinelles (« NC »,
  « inconnu », « sans objet »…) n'entrent jamais dans une clé, et un appartement sans lot est
  bloquant (deux appartements fusionneraient).
- Diagnostic : `(bien, type, date de visite, diagnostiqueur)`, contrainte d'unicité en base.
  Re-verser met à jour ; les points de contrôle et mesures du diagnostic sont remplacés, pas
  ajoutés.
- Les nombres sont stockés en unité canonique **et** avec la valeur et l'unité d'origine.

## L'IA ne déduit jamais un verdict

Le prompt l'interdit et le mock respecte la même règle. Les seuls calculs faits par le code
sont **déterministes et documentés** : verdict « sans anomalie » d'un diagnostic composite
(dans la vue, jamais saisi), date de validité selon la règle du type, présence de plomb à
partir du seuil réglementaire quand le document ne l'écrit pas. Une classe énergie imprimée en
contradiction avec la consommation est versée telle qu'écrite et signalée par le moteur qualité.

## File de tâches en base plutôt que Redis

Moins de pièces à exploiter. `SELECT … FOR UPDATE SKIP LOCKED` permet plusieurs workers sur
PostgreSQL ; chaque étape réclame aussi son rapport par un `UPDATE … WHERE statut = …`
(compare-and-set), ce qui garantit le traitement unique y compris sous SQLite. Le long appel à
l'IA se fait **hors transaction** ; un résultat qui arrive après le watchdog est ignoré.

## Revue : verrou consultatif, propagation bornée

- Un rapport, un relecteur : verrou à expiration (15 min), libéré par son seul détenteur ;
  reprise possible en voyant le détenteur, et journalisée.
- La propagation d'un alias est bornée en nombre (200) et en durée (10 s), sur une liste
  d'identifiants figée au départ (jamais un décalage sur une liste qui rétrécit). Le reste est
  traité par le rejeu des alias en tâche de fond.
- Triage de la file par cause (champ, valeur du document, valeur de la référence) avec les
  mêmes quatre décisions par lot ; les rapports ouverts par un collègue sont ignorés.
- Validation forcée : motif obligatoire, journalisé ; elle lève les désaccords à arbitrer mais
  jamais les erreurs techniques (date absente, unité inconnue).

## Mode mock : un extracteur à règles

Le fournisseur `mock` n'est pas un faux qui renvoie des constantes : c'est un extracteur
déterministe qui lit le texte du PDF (couche texte ou OCR) avec les libellés des quatre
cabinets fictifs. Il permet de faire tourner toute la chaîne, les tests et la démo sans clé ni
réseau. Sa précision mesure la chaîne, pas un modèle ; le benchmark sait mesurer un vrai modèle
(`--reel`) quand une clé est présente.

## Texte des PDF : positions des mots, OCR de repli, cache

- Les lignes sont reconstruites à partir des positions des mots pour garder les colonnes des
  grilles (points de contrôle, matériaux), rendues « cellule | cellule ».
- Une page sans texte passe en OCR (tesseract, 300 dpi, meilleur de deux modes de
  segmentation). Le texte est mis en cache par fichier : une reprise ne refait pas l'OCR.

## Rôles

Vérifiés côté serveur sur chaque route ; un test parcourt toutes les routes et échoue si l'une
ne déclare pas son rôle. Un compte inconnu est Lecteur (règle de la spécification) ; un
visiteur non connecté aussi. Le dernier administrateur ne peut pas être rétrogradé.

## Contraintes en base et index mesurés (#132)

Décision d'Alexandre (11 déc) : la base vérifie elle-même la cohérence, et on n'ajoute un index
que s'il fait gagner nettement, mesures à l'appui.

**Contraintes** (migrations `0017` et `0018`, liste dans `docs/modele.md` §7.1) : 27 `CHECK` sur 16 tables
des quatre domaines, uniquement pour des règles que le code garantit déjà (statut connu, rôle
connu, compteurs positifs, pages de liasse cohérentes, validité après la visite, confiance entre
0 et 1, durée de bail positive…). Une contrainte ne remplace jamais un contrôle qui envoie en
revue : ce qui vient du document et peut être faux (échéance avant la date de facture, montants,
kilométrage, validité d'une contre-visite calculée depuis une date lue) reste un contrôle du
moteur qualité, pas une contrainte — sinon une validation forcée planterait au versement.
Écartés pour l'instant : les codes de domaine et de type (le registre grandit, chaque ajout
demanderait une migration) ; les décisions de revue (vocabulaire de l'équipe Contrôle) ;
`passages` (reconstruire la table sous SQLite toucherait l'index plein texte, pour une règle
évidente du découpage). Le score du rapport (0 à 100) et l'archétype d'un diagnostic sont arrivés
avec `0018` (#212), une fois corrigées les données de tests qui écrivaient des valeurs hors règle.

Sous SQLite, ajouter un `CHECK` reconstruit la table (`batch_alter_table`) ; la migration coupe
les clés étrangères pendant la reconstruction, sinon supprimer l'ancienne `rapports` échoue (lignes
du journal qui la référencent) ou efface en cascade ses passages et son historique.

**Index : méthode.** PostgreSQL 16 local, démo `diagbase demo --domaine tous --n 1000
--n-vitrine 100` (1 319 rapports, 11 064 lignes de journal, 2 219 scores, 741 diagnostics). Les
requêtes sont les **vraies** : 184 requêtes distinctes capturées en appelant l'API (écrans Suivi —
tous domaines, par statut, par domaine —, détail d'un rapport, file de revue et tri, tableau de
bord par domaine, journal, doublons) et les exemples de questions des quatre domaines (SQL
produit et requêtes du dictionnaire sur les vues). Chaque requête passe en `EXPLAIN ANALYZE`,
avec et sans l'index **en alternance** (index créé dans une transaction puis annulé, 20 tours,
médiane) : la charge de la machine touche les deux côtés pareil. Même mesure sur une copie
synthétique ×10 (rapports, journal et scores dupliqués : 13 190 rapports) pour voir la tendance.

**Règle** : on garde un index s'il rend une requête d'écran au moins 4 fois plus rapide et lui fait
gagner au moins 0,5 ms sur la démo, si le gain grandit avec le volume, et s'il ne ralentit aucun
écran au-delà du bruit une fois les index retenus en place.

Temps base de données par écran (somme des médianes, ms) :

| Écran | Démo, sans | Démo, avec | ×10, sans | ×10, avec |
|---|---:|---:|---:|---:|
| Suivi (liste et compteurs) | 4,48 | 1,41 | 32,70 | 3,79 |
| File de revue | 2,70 | 2,78 | 11,16 | 11,64 |
| Tableau de bord | 9,77 | 9,65 | 68,09 | 58,73 |
| Détail d'un rapport | 0,20 | 0,27 | 0,19 | 0,18 |
| Questions (4 domaines, 97 requêtes) | 26,51 | 25,74 | 27,62 | 27,75 |

Requêtes qui changent de plan (ms, démo puis ×10) :

| Requête (écran) | Index utilisé | Démo | ×10 |
|---|---|---|---|
| 100 derniers rapports, tous domaines (Suivi) | `ix_rapports_maj_le` | 0,94 → 0,07 | 6,37 → 0,06 |
| 100 derniers d'un statut (Suivi) | `ix_rapports_maj_le` | 1,00 → 0,13 | 7,04 → 0,11 |
| 100 derniers de l'immobilier (Suivi) | `ix_rapports_domaine_maj_le` | 0,90 → 0,25 | 6,71 → 0,24 |
| compteurs par statut de l'immobilier (Suivi) | `ix_rapports_domaine_statut` | 0,85 → 0,17 | 6,93 → 1,06 |
| plus ancien rapport d'un statut (Tableau de bord) | `ix_rapports_maj_le` | 0,44 → 0,05 | 3,68 → 0,05 |
| idem pour un domaine (Tableau de bord) | `ix_rapports_domaine_maj_le` | 0,50 → 0,05 | 4,67 → 0,05 |

**Retenus** (sur `rapports`) : `ix_rapports_maj_le`, `ix_rapports_domaine_maj_le`,
`ix_rapports_domaine_statut`. Le premier seul ralentissait les requêtes « statut + domaine » d'une
vitrine (0,08 → 0,45 ms : le planificateur parcourait tout l'ordre chronologique) ; le deuxième
corrige cela. Petit recul toléré : identifiants en revue de l'immobilier sur la copie ×10
(4,7 → 5,3 ms, la quasi-totalité des lignes) ; sur la démo, la même requête passe de 0,44 à 0,18 ms.

**Écartés** (aucun gain mesurable, ou dans le bruit) : `journal (rapport_id, horodatage)` (dernière
action des rapports en revue), `journal (horodatage, etat_avant, etat_apres)` (débit du tableau de
bord), `scores_historique (rapport_id, calcule_le)`, `rapports (statut, domaine)` (équivalent à
`(domaine, statut)`, un peu moins bon). **Questions** : aucun index ; les requêtes sur les vues
lisent toute la table (agrégats, valeurs distinctes) et prennent moins de 1,5 ms chacune à la
démo ; un index ne change pas leur plan.

Coût : chaque changement d'état met à jour `maj_le`, donc deux index de plus à tenir à chaque
transition ; le benchmark (SQLite, 200 documents de l'immobilier) n'en montre pas le coût : 153 s,
contre 154 s sur `main` sur la même machine. 

**Index retiré** (`0018`, #212) : `ix_rapports_domaine` (migration 0011), début de
`ix_rapports_domaine_maj_le` et de `ix_rapports_domaine_statut`. Même méthode que ci-dessus (184
requêtes réelles, `EXPLAIN ANALYZE` alterné avec et sans l'index, supprimé dans une transaction
annulée) : aucune requête ne l'utilise, ni sur la démo (1 319 rapports, total 65,0 → 65,8 ms, dans
le bruit) ni sur la copie ×10 (206,9 → 202,9 ms) ; aucun plan ne change. Un index de moins à tenir
à chaque dépôt.

## Recherche par le sens, en option (#134)

Décision d'Alexandre (11 déc) : recherche par le sens **en option**, jamais requise.

- **Réglage** : `DIAGBASE_EMBEDDINGS_MODEL` vide (défaut) = option inactive, rien ne change. Sinon :
  `mock` (faux modèle déterministe, sans réseau : tests et démonstration), `fastembed/<modèle>` (modèle
  local ONNX, extra `.[vecteurs]`, téléchargé au premier usage) ou tout modèle d'embeddings de litellm
  (API distante, ou `ollama/<modèle>` pour un serveur Ollama local).
- **Stockage** : colonne `passages.vecteur` ajoutée seulement si l'option est active (voir
  `docs/modele.md` §7.2). PostgreSQL : pgvector, recherche exacte par distance cosinus (`<=>`), sans
  index approché : quelques dizaines de milliers de passages se parcourent en quelques millisecondes, et
  un index HNSW exigerait une dimension fixe. Sans pgvector sur le serveur, l'option reste sans effet
  (avertissement dans le journal).
- **Docker (#220)** : option **active par défaut**, base `pgvector/pgvector:pg16`, extra `.[vecteurs]`
  et petit modèle local multilingue `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
  (fastembed, environ 220 Mo, 384 dimensions, sans préfixe de requête) **téléchargé à la construction
  de l'image** (`HF_HUB_OFFLINE=1` ensuite : aucun téléchargement au lancement). Si le téléchargement
  échoue à la construction, l'image se construit quand même et `docker/vecteurs.sh` vide l'option :
  recherche par les mots seuls. Une base créée avant l'option garde ses passages sans vecteur :
  `docker compose exec app diagbase passages --reconstruire`.
- **Calcul** : à l'indexation des passages (extraction d'un rapport) et par `diagbase passages
  --reconstruire`. Une panne du modèle (réseau, clé) n'empêche jamais l'extraction : les passages sont
  enregistrés sans vecteur.
- **Recherche hybride** : classement plein texte et classement par le sens fusionnés par rangs
  réciproques (RRF, k = 60), dans la recherche de l'assistant. Même forme de réponse pour l'appelant ;
  une panne du modèle redonne le classement plein texte. **Le sens ne répond jamais seul** : si les mots
  ne trouvent rien, aucun passage n'est rendu, car les passages « les plus proches » existent toujours,
  même pour une question que les documents ne traitent pas (l'assistant doit alors dire qu'il ne trouve
  pas). Décision du chef (23 déc, sur #1) : c'est la règle ; un seuil de similarité pourra être étudié
  après une mesure avec un vrai modèle.
- **Mesure** : `python -m tests.donnees.mesure_sens` sur le jeu de questions de l'assistant. Pas encore
  de mesure réelle : le réseau de la session de travail refuse le téléchargement des modèles
  (huggingface.co). Avec le faux modèle, le plein texte seul et l'hybride font 10/10 au rang 1 et 2/2
  questions sans réponse restent vides : ce jeu, écrit pour le plein texte, ne contient pas de
  reformulation ; il faudra des questions formulées autrement que les rapports pour voir l'apport.
  Réponse combinée (#220) : `python -m tests.questions.mesure_combinee` (11 questions combinées dont
  4 reformulations, `tests/questions/jeu_combine.py`). Faux modèle : mots seuls et hybride identiques
  (10/14 documents attendus, rang 1 4/4, reformulations 2/4, sans réponse dites 2/2, **0 passage hors
  de la sélection SQL**) ; rédaction déterministe : chaque phrase inventée retirée, 0 phrase gardée
  sans source valide. Les deux reformulations manquées n'ont aucun mot en commun avec les rapports
  (« préconisent », « recommandent » face à « Recommandations » en SQLite) : le sens ne peut pas les
  rattraper, puisqu'il ne répond jamais seul. Mesure avec le vrai modèle à faire dans Docker (le
  réseau de la session de travail refuse huggingface.co).

## Réponse combinée : SQL puis passages (#220)

Décision d'Alexandre (23 déc). Une question qui choisit des documents **et** demande ce qu'ils disent
(« les DPE classés G à Valbrune : que disent leurs recommandations ? ») : 1) la requête SQL habituelle
(traduction, garde-fou, lecture seule) donne le tableau ; 2) le même filtre, réécrit
`SELECT DISTINCT [id,] rapport_id FROM <vue> WHERE <même filtre>` et repassé au garde-fou, donne les
documents derrière le tableau (et la ligne de chaque document) ; une requête qui n'est pas un simple
filtre de la vue (HAVING, sous-requête, union…) n'est pas reliée : tableau seul ; 3) recherche hybride
**restreinte à ces documents**, avec les seuls mots de contenu (les mots de critère — valeurs du filtre,
mots de la reformulation, nom du domaine, mots sans lesquels le SQL change — sont retirés), 5 passages
au plus, 2 par document ; 4) avec clé, l'IA rédige à partir du tableau (lignes `L1`…, 20 premières) et
des passages, chaque phrase cite `[L2]` ou `[1]`, une phrase sans citation valide est retirée ; sans
clé, tableau + passages. Routage sans IA : question « que disent… » **et** (nombre ou liste demandés,
ou au moins deux critères reconnus) **et** des mots de contenu restants ; un seul critère (« où est-il
question de termites dans la charpente ? ») reste une question sur les documents.
