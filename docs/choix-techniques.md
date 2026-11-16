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
