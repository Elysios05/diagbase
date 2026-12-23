# Guide utilisateur

DiagBase rassemble les diagnostics immobiliers (DPE, amiante, plomb, électricité, gaz, termites,
ERP, Carrez) lus automatiquement dans des rapports PDF ou Word, et répond en français à des
questions comme « quels DPE sont classés F ou G ? ».

L'application s'ouvre dans le navigateur à l'adresse du serveur suivie de `/app/` (l'adresse
`/` y mène aussi). Elle fonctionne sur ordinateur comme sur téléphone.

## Rôles et droits

Chaque personne a un rôle. Le serveur vérifie le rôle à chaque action : un bouton absent de
votre écran correspond à une action que votre rôle ne permet pas.

| Rôle | Ce qu'il permet |
|---|---|
| Lecteur | consulter le tableau de bord, le suivi et les rapports ; interroger la base ; exporter |
| Relecteur | en plus : déposer des documents, relire les rapports (revue), reclasser un rapport |
| Administrateur | en plus : relancer un rapport en erreur, administration (doublons, fusions, standardisation, alias, comptes, réglages, webhooks, archivage, sauvegarde), auto-test et journal sur le tableau de bord |

Sans compte, vous êtes **lecteur** : vous pouvez consulter et interroger la base sans vous
connecter. Un visiteur non connecté n'a pas d'historique de questions (voir
[Historique](#historique)).

Le menu en haut de l'écran suit votre rôle :

- tout le monde : **Tableau de bord**, **Interroger**, **Assistant**, **Suivi** ;
- relecteur et administrateur : **Dépôt**, **Revue** et le compteur « N à relire » ;
- administrateur : **Administration**.

## Se connecter

![Écran de connexion](captures/react/connexion-bureau.png)

1. Cliquez sur **Se connecter** en haut à droite.
2. Saisissez votre **identifiant** et votre **mot de passe**, puis **Se connecter**.
3. Vous arrivez sur le tableau de bord. Votre nom et votre rôle s'affichent en haut à droite.

Si l'identifiant ou le mot de passe est faux, le message d'erreur s'affiche sous le formulaire.

**Comptes de démonstration** : `lecteur`, `relecteur`, `admin` ; le mot de passe est identique
à l'identifiant.

Pour vous déconnecter : **Se déconnecter**, à côté de votre nom.

### Mot de passe provisoire

Un compte créé par un administrateur, ou dont il a réinitialisé le mot de passe, reçoit un
mot de passe **provisoire**. Tant qu'il n'est pas changé, DiagBase ouvre **Mon compte** à la
place de tout autre écran, avec le message « Votre mot de passe est provisoire : choisissez-en un
nouveau pour accéder à DiagBase. » (voir [Mon compte](#mon-compte)). Le serveur refuse lui aussi
toute autre action jusque-là ; seule la déconnexion reste possible.

## Visite guidée

![Visite guidée](captures/react/visite-accueil-bureau.png)

À la première connexion sur un navigateur, une courte visite présente les écrans que votre rôle
permet d'utiliser :

- lecteur : bienvenue, tableau de bord, suivi, interroger ;
- relecteur : en plus, revue et dépôt ;
- administrateur : en plus, administration et réglages.

Boutons : **Suivant**, **Précédent**, **Terminer**, ou **Passer la visite**. La touche
<kbd>Échap</kbd> la ferme aussi.

La visite ne s'ouvre d'elle-même qu'**une fois par compte et par navigateur**. Pour la revoir :
**Mon compte** → **Lancer la visite**. Pour qu'elle s'ouvre de nouveau à la prochaine connexion :
cochez « Ouvrir la visite à la prochaine connexion sur ce navigateur ». Un visiteur non connecté
n'a pas de visite.

## Tableau de bord

![Tableau de bord](captures/react/refonte-accueil-immobilier-bureau-clair.png)

C'est la page d'accueil, ouverte à tous. Elle se met à jour toute seule.

### Les quatre chiffres clés

- **Rapports reçus**, avec le nombre en cours de traitement ;
- **Validés sans intervention** : la part des rapports versés sans revue humaine, et le seuil
  qualité en vigueur (sur 100) ;
- **À revoir** : le nombre de rapports qui attendent une décision et l'ancienneté du plus
  ancien. Un clic ouvre le suivi filtré sur « À revoir » ;
- **Expirent sous 90 jours** : les documents à renouveler bientôt ; pour les factures et pour
  « Tous », ce chiffre est remplacé par **Rejetés** (écartés par un relecteur).

Sous les trois premiers chiffres, une **courbe des 30 derniers jours** (jours UTC) : rapports déposés
chaque jour, rapports versés chaque jour, rapports en revue à la fin de chaque jour. « Voir l'activité
jour par jour » donne les mêmes chiffres en tableau. Un tiret (« — ») veut dire que l'historique de ce
jour a été purgé : ce n'est pas un zéro.

Le **coût IA estimé** (total et moyenne par rapport) est plus bas, sous « Exploitation ».

### L'indicateur du domaine

À côté de « À traiter en priorité », calculé **sur les documents versés seulement** :

- diagnostics immobiliers : nombre de DPE par classe énergie, de A à G ;
- factures : total TTC par fournisseur (les cinq premiers), avoirs déduits ;
- baux : loyer mensuel moyen hors charges, par type de bail ;
- contrôles techniques : résultats favorables et défavorables.

Une valeur absente n'est jamais comptée comme un zéro : le bloc dit combien de documents n'ont pas de
valeur lue, et combien attendent encore en revue. Dans « À traiter en priorité », le fournisseur et le
montant d'une facture sont ceux **lus dans le document**, à vérifier pendant la revue.

En dessous, « Diagnostics par type » peut afficher **moins de diagnostics que de rapports versés** : deux
rapports qui décrivent le même diagnostic (même bien, même type, même date de visite, même
diagnostiqueur) ne donnent qu'un diagnostic en base.

### Progression de la pipeline

La part des rapports qui ont quitté la file de traitement automatique, puis : rapports encore
en file, rapports qui attendent une personne (à revoir ou en erreur), rapports terminés (versés,
archivés ou rejetés), débit récent, **temps restant estimé** et plafond d'extractions par minute
(réglé par un administrateur). Ce bloc se rafraîchit toutes les 5 secondes.

### Dérive des scores

Pour chaque type de diagnostic et chaque diagnostiqueur, DiagBase compare le score moyen des
derniers rapports à celui des rapports précédents. Une alerte apparaît dès une baisse importante
(le seuil en points est indiqué sous le bloc). « Aucune dérive détectée » : tout va bien.

### Volumes par état

Le nombre de rapports dans chaque état. Un clic sur un état ouvre le suivi filtré sur cet état.
La signification des états est dans [États d'un rapport](#états-dun-rapport).

### Santé du système

L'état du serveur et de la base (« OK » et la version), et le **dernier battement des workers**
(les programmes qui traitent les rapports en arrière-plan). Un worker sans signe de vie depuis
plus longtemps que le délai réglé par l'administrateur est signalé « Worker silencieux ».

### Auto-test et journal (administrateurs)

Les administrateurs voient en plus :

- **Auto-test** : **Lancer l'auto-test** vérifie la base, la vue interrogée, le garde-fou SQL et
  l'accès en lecture seule. Résultat : « Tous les contrôles passent » ou la liste des contrôles
  en échec ;
- **Journal récent** : les 30 derniers événements (changements d'état, décisions, réglages),
  avec un lien vers le rapport concerné.

## Déposer des documents

Réservé aux relecteurs et administrateurs : menu **Dépôt**.

![Écran de dépôt](captures/react/depot-choix-bureau.png)

1. Glissez les fichiers dans la zone de dépôt, ou cliquez sur **Choisir des fichiers**.
2. Vérifiez la liste : chaque fichier peut être retiré (**Retirer**), ou toute la liste vidée.
3. Cliquez sur **Déposer le fichier** (ou **Déposer les N fichiers**).
4. Le bloc **Résultat du dépôt** affiche une ligne par fichier dès que le serveur a répondu,
   avec une barre de progression. Une fois terminé, **Suivre la file** ouvre le suivi.

### Formats acceptés

- **PDF texte** (le texte est sélectionnable) ;
- **PDF scanné** (une image de papier) : le texte est lu par reconnaissance de caractères (OCR) ;
  une page un peu penchée est redressée avant la lecture. Ces rapports portent l'étiquette
  **OCR** dans le suivi ;
- **Word (.docx)**.

Le format est reconnu d'après le contenu du fichier, pas d'après son nom. Un ancien document Word
**.doc** (Word 97-2003) est refusé : enregistrez-le en .docx avant de le déposer. Tout autre
fichier est refusé avec son motif.

### Taille maximale : 50 Mo

Chaque fichier doit faire **50 Mo au plus**. Un fichier trop gros est signalé dès qu'il est
choisi (« Trop volumineux ») ; s'il est quand même envoyé, le serveur le refuse.

### Déposer une archive .zip

Pour envoyer un lot d'un coup, déposez une **archive .zip** qui contient vos documents (PDF,
Word), dans des dossiers ou non. Le résultat affiche le nom de l'archive, le nombre de documents
trouvés, puis **une ligne par document** (« lot.zip › dossier/rapport.pdf ») avec son étiquette
habituelle. Le domaine choisi s'applique à tous les documents de l'archive.

![Dépôt d'une archive .zip](captures/react/sorties-depot-zip-bureau.png)

Limites et protections :

- une archive fait **200 Mo au plus** et un envoi dépose **200 documents au plus** ; les suivants
  sont refusés avec le motif ;
- chaque document de l'archive suit les règles habituelles (formats, 50 Mo, doublons, liasses) ;
- les dossiers et fichiers système (`__MACOSX`, `.DS_Store`) sont ignorés ;
- sont refusés : un chemin qui sort de l'archive (`../…`) ou absolu, un fichier chiffré, une
  archive dans l'archive, une archive qui dépasse 500 Mo une fois décompressée.

### Dossiers multi-diagnostics (liasses)

Un PDF qui contient plusieurs diagnostics à la suite (par exemple DPE + amiante + électricité),
qu'il soit en texte ou scanné, est une **liasse**. DiagBase la **découpe au dépôt** : un rapport
par diagnostic, chacun avec ses pages.

![Dépôt d'une liasse](captures/react/depot-liasse-bureau.png)

Le résultat du dépôt l'indique : « … découpé en N diagnostics (liasse n° …, rapports n° …) »,
suivi de la liste des rapports créés, avec leur type et leurs pages. Chaque rapport est ensuite
traité et relu séparément. Depuis la fiche d'un de ces rapports, la liasse entière reste
consultable (voir [Liasse d'origine](#liasse-dorigine)).

Un document Word et un PDF d'une seule page ne sont jamais découpés.

### Résultat de chaque fichier et doublons

| Étiquette | Signification |
|---|---|
| Déposé | nouveau rapport créé (lien « Voir le rapport n° … ») |
| Déjà connu | fichier identique déjà traité (même empreinte) : ignoré, rien n'est retraité |
| Remplacé | le fichier était à revoir, rejeté ou en erreur : il est remplacé et repart au début du traitement |
| Refusé | le motif est affiché (format, taille, fichier en cours de traitement…) |
| Erreur | l'envoi n'a pas abouti (réseau, session expirée…) : réessayez |

Un fichier **en cours de traitement** est refusé : attendez qu'il soit traité, puis redéposez-le.
Déposer une nouvelle version d'un fichier **portant le même nom** qu'un rapport à revoir, rejeté
ou en erreur remplace ce rapport.

### Dossier surveillé (gros volumes)

Pour un lot important, copiez les documents dans le **dossier surveillé** dont le chemin est
affiché sur la page Dépôt. Ils sont déposés au passage suivant des workers, avec les mêmes règles
(formats, taille, doublons, découpage des liasses).

## Suivi des rapports

Menu **Suivi**, ouvert à tous.

![Suivi des rapports](captures/react/suivi-bureau.png)

La liste montre, pour chaque rapport : numéro, fichier (étiquette **OCR** si scanné), état, type
de diagnostic, score qualité, **reprises** (nombre de nouvelles tentatives d'extraction :
structure / données) et date de mise à jour. Si un relecteur a le rapport ouvert, l'étiquette
« en revue : *nom* » s'affiche.

- Les boutons en haut filtrent par état, avec le nombre de rapports de chaque état. **Tous**
  enlève le filtre. Le filtre est dans l'adresse de la page : vous pouvez la mettre en favori.
- La liste montre les 300 rapports mis à jour le plus récemment. S'il y en a davantage, la ligne
  au-dessus du tableau l'indique (« Les 300 derniers mis à jour sur 1 250 ») ; filtrez par état
  pour retrouver les autres.
- La liste se met à jour toute seule (toutes les 5 secondes).
- Un clic sur le nom du fichier ouvre la [fiche du rapport](#fiche-dun-rapport).
- **Exporter en CSV** ou **Exporter en Excel** télécharge la liste avec le filtre d'état et le
  domaine choisis (voir [Exporter une liste](#exporter-une-liste)).

### Exporter une liste

Le suivi et la file de revue s'exportent en **CSV** (UTF-8, séparateur point-virgule : s'ouvre
directement dans Excel en français) ou en **Excel** (.xlsx). Le fichier reprend les filtres de
l'écran (état, domaine) et contient jusqu'à 10 000 lignes, pas seulement celles affichées. Il
indique sa **provenance** : liste, domaine, filtre, date, auteur, nombre de lignes. Les valeurs
sont écrites comme à l'écran (états et types en français, dates jj/mm/aaaa). La file de revue
garde son ordre et n'est exportable que par les relecteurs.

![Boutons d'export du suivi](captures/react/sorties-suivi-export-bureau.png)

### États d'un rapport

| État | Signification |
|---|---|
| Déposé | en attente de traitement |
| Extraction en cours, Extrait, Structuré, Validé | traitement automatique en cours |
| Versé | les diagnostics sont dans la base et interrogeables |
| Archivé | versé, et le fichier rangé aux archives (toujours interrogeable) |
| À revoir | une décision humaine est nécessaire (voir [Revue](#revue-des-rapports)) |
| Rejeté | écarté par un relecteur : rien n'est versé ; le fichier peut être redéposé |
| Erreur | problème technique : un administrateur doit le relancer |

### Relancer un rapport

Il y a deux façons de relancer un rapport, selon son état :

- **Rapport en erreur** (administrateurs) : ouvrez la fiche du rapport → **Actions sur le
  rapport** → **Relancer le rapport en erreur**. Un **motif est obligatoire** ; il est inscrit au
  journal avec l'erreur précédente. Le rapport repart au début du traitement, compteurs de
  reprises remis à zéro. Un rapport en erreur ne repart jamais tout seul.
- **Rapport à revoir** (relecteurs) : sur l'écran de revue, **Relancer l'extraction** abandonne
  l'extraction actuelle et la refait (voir [Autres actions de revue](#autres-actions-de-revue)).

Redéposer le même fichier relance aussi un rapport à revoir, rejeté ou en erreur.

## Fiche d'un rapport

Ouverte depuis le suivi, le tableau de bord, une réponse à une question ou un dépôt. Ouverte à
tous ; elle se met à jour toute seule tant que le rapport est en traitement.

![Fiche d'un rapport](captures/react/detail-bureau.png)

En haut : nom du fichier, état, type, score sur 100, étiquette « texte obtenu par OCR » pour un
scan, qui l'a déposé et quand, et le lien **Ouvrir le PDF dans un nouvel onglet** (ou
**Télécharger le document Word**). Un message d'erreur éventuel s'affiche juste en dessous.

Pour un relecteur, un rapport à revoir affiche le bouton **Relire ce rapport**.

La fiche contient ensuite :

- **Le bien, d'après le document** : adresse, lot, type de bien, année de construction,
  surface, référence cadastrale, et l'extrait justificatif ;
- **Diagnostics versés** : type, date de visite, validité, classe ou valeur, résultat
  (présence / absence), points de contrôle et anomalies ;
- **Document** : la page du document et la confiance par champ (voir ci-dessous) ;
- **Score qualité expliqué** : les erreurs bloquantes, puis le calcul critère par critère ;
- **Journal** : tous les changements d'état et actions, avec leur auteur et leur date ;
- **Historique des valeurs** : voir ci-dessous ;
- **Données extraites (JSON)**, repliées, pour les curieux.

### Historique des valeurs

Chaque valeur modifiée depuis l'extraction a sa ligne : date, champ, ancienne → nouvelle
valeur, origine (**Revue**, **Alias**, **Fusion**, **Relance**, **Administrateur**), auteur
(« automatique » pour un changement fait par DiagBase) et motif. Sans modification, la section
indique « Aucune valeur modifiée depuis l'extraction. ».

![Historique des valeurs](captures/react/rapport-historique-bureau.png)

### Page du document et zones encadrées

Pour un PDF, la section **Document** affiche une page à la fois (**‹ Précédente** /
**Suivante ›**). Cliquez sur un champ de la liste de confiance : sa valeur est **encadrée** sur la
page où elle est écrite, et une phrase dit où elle se trouve (« encadré sur cette page », « écrit
page 3 », « non retrouvé dans le document »…). À l'ouverture, le champ le plus douteux est choisi.

![Zones encadrées sur la page](captures/react/zones-detail-bureau.png)

Si la page ne peut pas être affichée, ouvrez le PDF dans un nouvel onglet.

### Confiance par champ

Chaque champ extrait reçoit un niveau de confiance, affiché par une couleur **et** un mot :

- **Douteuse** (rouge) ;
- **À vérifier** (orange) ;
- **Sûre** (vert).

La liste est triée **du plus douteux au plus sûr**. Sous chaque champ, les raisons du niveau
(par exemple une valeur introuvable dans le texte, ou en désaccord avec la référence).

### Document Word

Un document Word ne s'affiche pas page par page dans le navigateur : la fiche montre **le texte
lu par DiagBase** et un lien pour télécharger le document. Il n'y a ni zones encadrées ni liste
de confiance pour un document Word.

### Liasse d'origine

Un rapport découpé d'une liasse affiche « Extrait de la liasse « *fichier* », pages X–Y » et le
lien **Ouvrir la liasse entière (N pages)**, pour voir le dossier complet tel qu'il a été déposé.

![Rapport issu d'une liasse](captures/react/rapport-liasse-bureau.png)

### Reclasser un rapport

Si le type de diagnostic détecté est faux (un DPE pris pour un rapport amiante, par exemple), un
relecteur peut, sur un rapport **à revoir** ou **en erreur** : **Actions sur le rapport** →
**Reclasser (mauvais type de diagnostic)**, choisir le bon type, ajouter un motif facultatif, puis
**Reclasser**. Le rapport repart en extraction avec ce type ; l'action est journalisée. La même
action existe sur l'écran de revue.

## Revue des rapports

Réservée aux relecteurs et administrateurs : menu **Revue**. Le compteur « N à relire » du menu
indique combien de rapports attendent, dont combien sont ouverts par un collègue.

Un rapport arrive en revue quand son score est sous le seuil, qu'une erreur bloquante empêche son
versement, qu'une valeur est en désaccord avec la référence, ou que l'extraction n'a rien donné
d'exploitable après plusieurs essais.

### La file de revue

![File de revue](captures/react/revue-file-bureau.png)

La file liste les rapports à revoir, avec la raison (« 2 désaccord(s) avec la référence », « score
sous le seuil », première erreur bloquante…), l'**impact** (nombre de rapports corrigés par une
même décision), l'ancienneté et qui l'a ouvert. **Ordre** : les rapports dont la cause touche le
plus de rapports d'abord, puis ceux qui attendent depuis le plus longtemps.

**Commencer la revue** ouvre le premier rapport libre (ceux ouverts par un collègue sont sautés).
Vous pouvez aussi cliquer sur un fichier. **Exporter en CSV** / **Exporter en Excel** télécharge la
file dans son ordre (voir [Exporter une liste](#exporter-une-liste)).

### Causes les plus fréquentes (décision groupée)

En haut de la file, les causes qui bloquent plusieurs rapports sont regroupées : champ, valeur
dans le document, valeur dans la référence, nombre de rapports. Choisissez une décision dans la
liste, puis **Appliquer à N** : après confirmation, elle s'applique à tous les rapports de la
cause, **sauf ceux qu'un collègue a ouverts**.

![Décision groupée](captures/react/revue-lot-bureau.png)

### L'écran de revue

![Écran de revue](captures/react/zones-revue-bureau.png)

L'écran a trois parties :

- **le document** : la page du PDF avec la valeur choisie encadrée (ou le texte lu pour un
  document Word) ;
- **Confiance par champ** : tous les champs **triés du plus douteux au plus sûr** ; un clic sur
  un champ montre où il est écrit dans le document ;
- **les décisions** : « Ce qui bloque », puis les désaccords avec la référence, et tous les
  champs extraits.

En ouvrant un rapport, vous prenez son **verrou de revue** : personne d'autre ne peut décider sur
ce rapport pendant 15 minutes. Si un collègue l'a déjà ouvert, un message le dit ; vous pouvez le
consulter, ou **reprendre le verrou** (la reprise est journalisée). Sans le verrou, les boutons
de décision restent grisés.

### Les quatre décisions sur un désaccord

Pour chaque désaccord, l'écran montre la valeur du **Document**, la valeur de la **Référence** et
l'extrait exact du document. Choisissez l'une des décisions :

| Décision | Ce rapport | Les rapports suivants |
|---|---|---|
| Garder la référence et mémoriser la variante | valeur de la référence | ceux écrits de la même façon sont corrigés automatiquement |
| Garder la référence, ici seulement | valeur de la référence | rien ne change (erreur ponctuelle du document) |
| Garder le document et corriger la référence | valeur du document | la référence était mal écrite : les suivants en profitent |
| Garder le document, ici seulement | valeur du document | rien ne change ; le critère est neutralisé pour ce seul rapport |

Les deux décisions « mémoriser » ne sont proposées que pour les champs qui acceptent des
variantes d'écriture (noms, organismes…).

Quand tous les désaccords ont une décision, cliquez sur **Enregistrer la décision**. S'il n'y a
aucun désaccord, enregistrer renvoie le rapport au contrôle qualité.

### Corriger un champ à la main

Dans **Tous les champs extraits**, la colonne **Corriger** permet de saisir une nouvelle valeur.
Laissez vide pour garder la valeur extraite. La correction part avec **Enregistrer la décision**.
Le type de diagnostic et les mesures avec unité (consommation, émissions, concentration) ne se
corrigent pas ici : relancez l'extraction, reclassez ou rejetez le rapport.

### Alias appris : la revue qui apprend

Une décision « mémoriser » crée un **alias** : une variante d'écriture (« St-Martin ») reliée à
la valeur retenue (« Saint-Martin »). Après l'enregistrement :

- le message dit combien d'autres rapports ont été corrigés grâce à votre décision, et combien
  sont sortis de la file de revue ;
- les variantes mémorisées sont rappelées sous le message ;
- les rapports suivants écrits de la même façon sont corrigés automatiquement.

![Résultat d'une décision avec alias](captures/react/revue-resultat-bureau.png)

Si la correction des autres rapports échoue, votre décision **reste enregistrée** : le message
l'indique, et ces rapports seront corrigés à leur prochaine extraction.

Les administrateurs voient et suppriment les alias dans **Administration → Alias**.

### Alias entre deux références cadastrales

Un alias qui relierait deux références cadastrales différentes (deux parcelles distinctes) est
refusé : ce n'est pas une variante d'écriture. Si vous êtes certain, saisissez un **motif** et
cliquez sur **Confirmer quand même** (le motif est journalisé). Sinon, corrigez la valeur à la
main.

![Confirmation d'un alias cadastral](captures/react/alias-cadastre-confirmation-bureau.png)

### Verdict illisible sur un scan

Quand l'OCR ne peut pas lire proprement un verdict (classe énergie, présence d'amiante, résultat
d'un point de contrôle…), DiagBase **laisse le champ vide plutôt que de deviner**. Le rapport
part toujours en revue, jamais versé automatiquement.

Dans la file, ces rapports sont regroupés sous « Résultat illisible sur le scan, à lire sur le
document ». Il n'y a **pas de décision groupée** : ouvrez chaque rapport et lisez le résultat
sur le document.

- Saisissez le verdict dans la colonne **Corriger** de « Tous les champs extraits ». Un verdict à
  l'intérieur d'une liste (point de contrôle, matériau, défaillance…) a sa propre ligne, sous la
  liste. Seule la ligne corrigée est débloquée.
- Une valeur hors de la liste autorisée est refusée ; le message donne les valeurs possibles.
- Pas de case **Corriger** ? La ligne n'a pas pu être identifiée sur le scan, ou son code figure
  deux fois : utilisez **Relancer l'extraction**, **Forcer la validation** ou **Rejeter le rapport**.

Une validation forcée (avec motif) accepte le verdict laissé vide ; le journal le précise.

### Deux lectures en désaccord

Quand la **double lecture** est active, DiagBase lit deux fois les champs critiques (classe énergie,
totaux, loyer, résultat d'un contrôle…). Si les deux lectures diffèrent, il **ne choisit pas** : le
champ reste vide et le rapport part en revue.

![Deux lectures en désaccord](captures/react/deux-lectures-revue-bureau-clair.png)

- Les deux valeurs sont côte à côte. Sur la page, la **1re lecture** est encadrée d'un trait plein,
  la **2de lecture** d'un trait en tirets, chacune avec son nom. **Voir page…** mène à sa zone.
- **Reprendre** copie une valeur dans la case « Valeur retenue » ; vous pouvez aussi en saisir une
  autre. Rien n'est présélectionné, et rien n'est enregistré avant **Enregistrer la décision**.
- « non lue » : cette lecture n'a rien trouvé, ou elle a échoué. « Zone introuvable » : cherchez la
  valeur vous-même dans le document.
- Une durée se saisit en mois : « 3 ans » est repris comme 36 mois.
- Sans bouton **Reprendre**, recopiez la valeur du document : son unité est à convertir, ou elle a pu être
  arrondie (montants d'au moins 10 000 € des rapports lus avant le 23 décembre 2026).
- Une ligne de liste (une défaillance, un risque…) se corrige de la même façon. Exception : une
  ligne que seule la 2de lecture a vue n'est **jamais créée**, et une ligne en double n'est pas
  corrigée au hasard. Le rapport reste bloqué : utilisez **Relancer l'extraction**, **Forcer la
  validation** ou **Rejeter le rapport**.

La fiche du rapport montre le même désaccord en lecture seule, puis la valeur retenue.

### Autres actions de revue

Sous les décisions, **Autres actions** :

- **Forcer la validation** : verse le rapport malgré son score. Motif obligatoire (5 caractères
  au moins), journalisé. Les erreurs techniques (date absente, unité inconnue…) bloquent toujours
  le versement. Forcer accepte aussi les verdicts illisibles laissés vides : ils sont versés vides,
  et le journal le précise ;
- **Rejeter le rapport** : rien n'est versé ; motif obligatoire. Le fichier pourra être redéposé ;
- **Reclasser (mauvais type de diagnostic)** : voir [Reclasser un rapport](#reclasser-un-rapport) ;
- **Relancer l'extraction** : abandonne l'extraction actuelle et la refait ;
- **Libérer sans décider** : rend le rapport aux collègues et revient à la file.

Toutes ces actions demandent une confirmation.

### Passer au rapport suivant

Après une décision ou une action, l'écran affiche le résultat et le bouton **Rapport suivant**.
Quand la file est vide : « La file de revue est vide. »

## Interroger la base en français

Menu **Interroger**, ouvert à tous, même sans compte.

![Questions en français](captures/react/questions-reponse-bureau.png)

1. Tapez votre question dans **Votre question**. Dès 2 lettres, des suggestions (valeurs de la
   base, variantes connues) s'affichent ; flèches du clavier puis <kbd>Entrée</kbd> pour en
   choisir une.
2. Cliquez sur **Poser la question**. Les exemples sous le champ remplissent la question d'un
   clic.

Exemples :

- « Quels DPE sont classés F ou G ? »
- « Diagnostics électricité avec anomalies à Valbrune »
- « Combien de diagnostics expirent dans 3 mois ? »
- « Amiante présente par ville »

### Lire la réponse

- **Ce qui a été compris** s'affiche en premier : vérifiez que c'est bien votre question.
- **Autres écritures** : si la base contient d'autres façons d'écrire la valeur demandée
  (« St-… » / « Saint-… »), elles sont proposées avec leur nombre de lignes. Cochez celles à
  inclure, puis **Relancer avec ce choix**. Tout décocher = exactement ce que vous avez écrit.
- **Complétude** : le nombre de lignes, et combien ont des champs vides. Un champ vide (—)
  signifie « **non renseigné dans le rapport** », pas « absent ». **Détail par colonne** donne le
  pourcentage de vides par colonne.
- **Aucun résultat** : des valeurs proches présentes dans la base sont proposées ; un clic
  reformule la question avec cette valeur.
- Le tableau affiche les 200 premières lignes ; l'export contient toutes les lignes. Au-delà de
  la limite du serveur, la réponse indique « limite atteinte : affinez la question ».
- Un numéro de rapport dans le tableau ouvre sa fiche.

### SQL affiché

**SQL exécuté** (replié sous la réponse) montre la requête exacte. Elle s'exécute **en lecture
seule**, sur une seule vue de la base ; DiagBase ne peut rien modifier en répondant.

Une requête refusée l'est avec son motif (« **Requête refusée.** … ») et, s'il y en a un, le SQL
proposé.

### Exporter

**Exporter en CSV** (séparateur point-virgule, s'ouvre dans Excel en français) ou **Exporter en
Excel**. Le fichier contient toutes les lignes et sa **provenance** : question, ce qui a été
compris, SQL, écritures incluses, date, auteur, nombre de lignes et de lignes incomplètes.

### Historique

À droite (ou en dessous sur téléphone), **Historique** liste vos dernières questions, avec leur
nombre de lignes ou « refusée ». **Rejouer le même SQL** relance exactement la même requête, sans
passer par l'IA : utile pour retrouver un résultat ou le comparer dans le temps.

Sans compte, il n'y a pas d'historique : les questions d'un visiteur ne sont pas conservées, et
rien ne peut être rejoué. **Connectez-vous** pour garder vos questions. L'export reste possible :
il exécute de nouveau la question ou les filtres affichés.

### Mode expert : filtres sans IA

![Mode expert](captures/react/questions-expert-bureau.png)

**Mode expert : filtres sans IA** (replié sous la question) permet de construire la requête
soi-même : une **colonne**, un **opérateur** (est égal à, contient, est parmi, est vide…) et une
**valeur**. **Ajouter un filtre** pour combiner plusieurs conditions, puis **Filtrer**. Pour
« est parmi », séparez les valeurs par un point-virgule (« F ; G »). Le SQL est construit par le
serveur et passe par le même garde-fou que les questions.

## Administration

Réservée aux administrateurs : menu **Administration**. Le sommaire en haut mène à chaque
section. Chaque fusion, réglage ou action est journalisé.

![Administration](captures/react/admin-bureau.png)

### Biens en double probable

DiagBase repère les biens probablement enregistrés deux fois et les présente par groupes. Pour
un groupe : choisissez le bien à **Conserver** et celui à **Supprimer**,
puis **Voir l'aperçu** (le bien conservé avant et après, les diagnostics déplacés), puis
**Confirmer la fusion**. Rien n'est fusionné automatiquement.

### Fusion de diagnostiqueurs

**Diagnostiqueurs en double probable** regroupe les diagnostiqueurs de même raison sociale et de
même organisme certificateur (le numéro de certification n'est pas comparé). Même démarche :
**Conserver** / **Supprimer**, **Voir l'aperçu** (diagnostics déplacés, diagnostics identiques
fusionnés en gardant le plus récent, champs complétés, avertissements), puis **Confirmer la
fusion**.

![Fusion de diagnostiqueurs](captures/react/admin-fusion-bureau.png)

### Historique et annulation des fusions

**Historique des fusions** liste les fusions de biens et de diagnostiqueurs. **Annuler la
fusion** remet les deux fiches et leurs diagnostics exactement dans leur état d'avant, tant que
les données concernées n'ont pas changé depuis.

### Standardiser une valeur

Pour remplacer une écriture par une autre dans toute la base : choisissez le champ, l'**écriture
à remplacer** et l'**écriture retenue**, puis **Prévisualiser** (nombre de lignes concernées) et
**Appliquer à N ligne(s)**. L'application crée aussi un **alias** pour que les prochains rapports suivent.

### Alias appris

La liste des alias nés des décisions de revue « mémoriser la variante » et des standardisations :
variante, valeur retenue, nombre d'utilisations, auteur. **Supprimer** un alias : les rapports
déjà corrigés restent tels quels ; les prochains ne le seront plus.

### Comptes et droits

- **Changer le rôle** d'un compte (Lecteur, Relecteur, Administrateur) ;
- **Désactiver** / **Réactiver** un compte (un compte désactivé ne peut plus se connecter) ;
- **Créer un compte** : identifiant (2 à 40 caractères : lettres, chiffres, `.` `_` `-`), nom,
  rôle et mot de passe provisoire ;
- **Réinitialiser un mot de passe** : nouveau mot de passe provisoire.

Un mot de passe créé ou réinitialisé ici est provisoire : la personne devra le changer. Le
**dernier administrateur actif** ne peut être ni rétrogradé ni désactivé.

### Réglages

![Réglages](captures/react/reglages-bureau.png)

- **Seuil de validation automatique** (40 à 100) : un rapport dont le score atteint le seuil est
  versé sans revue ; en dessous, il part en revue ;
- **Plafond d'extractions par minute** (0 = sans plafond) : limite les appels à l'IA pendant un
  gros arriéré ; affiché dans la progression du tableau de bord ;
- **Délai d'alerte « worker silencieux »** (1 à 1440 minutes).

Chaque réglage a son bouton **Enregistrer** ; chaque changement est journalisé (avant → après).
Sont aussi affichés, en lecture seule : le fournisseur IA, le nombre de reprises autorisées et le
watchdog. Le fournisseur et le modèle se règlent sur le serveur, pas dans l'interface.

### Webhooks

Un **webhook** prévient une autre application (un logiciel métier, un outil d'automatisation…)
quand un rapport est **versé**, **mis en revue** ou **en erreur** : DiagBase envoie à son adresse
un message JSON (événement, date, numéro, fichier, domaine, type, état, score du rapport).

![Webhooks](captures/react/sorties-webhooks-bureau.png)

- **Ajouter un webhook** : adresse de réception (`https://…`), secret (facultatif : vide, il est
  tiré au hasard), événements à envoyer, domaine (facultatif : tous par défaut). Le **secret
  s'affiche une seule fois**, juste après l'ajout : copiez-le pour l'application réceptrice ;
  ensuite seuls ses 4 derniers caractères restent visibles.
- **Signature** : chaque envoi porte l'en-tête `X-DiagBase-Signature: sha256=…`, le HMAC-SHA256
  du corps du message calculé avec le secret. L'application réceptrice refait le calcul et
  ignore un message dont la signature ne correspond pas. Les en-têtes `X-DiagBase-Evenement` et
  `X-DiagBase-Livraison` (numéro de l'envoi) accompagnent le message.
- **Tester** envoie un événement « test » ; **Mettre en pause** suspend les envois (rien n'est mis
  en file pendant la pause) ; **Supprimer** retire le webhook et son journal.
- **Nouvelles tentatives** : un envoi qui échoue (pas de réponse, réponse autre que 2xx) est
  retenté après 1 min, 5 min, 30 min, 2 h puis 6 h ; après 6 tentatives il passe en **Échec**.
- **Journal des envois** : les 50 derniers envois, avec leur état (En attente, Envoyé, Échec), le
  nombre de tentatives, le prochain essai et la dernière réponse.
- Les envois partent du **worker** : si aucun worker ne tourne, ils restent « En attente ».
- **Sécurité** : les adresses internes (localhost, réseau privé, adresses réservées) sont
  refusées, à l'ajout et avant chaque envoi ; les redirections ne sont pas suivies. Pour un
  récepteur sur la même machine ou le même réseau, l'administrateur du serveur peut lever cette
  protection avec le réglage `DIAGBASE_WEBHOOKS_URL_INTERNES=true`.

Chaque ajout, pause et suppression est journalisé.

### Archivage et sauvegarde

Section **Maintenance** :

- **Archiver les rapports versés** : leurs fichiers sont déplacés vers le dossier d'archives ;
  les diagnostics restent interrogeables ;
- **Télécharger une sauvegarde JSON** : toutes les tables, alias et journal compris. En
  production, une sauvegarde de la base PostgreSQL (`pg_dump`) reste recommandée en plus.

## Mon compte

Cliquez sur **votre nom** en haut à droite.

![Mon compte](captures/react/compte-ok-bureau.png)

- Votre identifiant, votre nom et votre rôle ;
- **Changer de mot de passe** : mot de passe actuel, nouveau, confirmation, puis **Changer le
  mot de passe**. Règles : **10 caractères au moins**, en mêlant lettres et chiffres ou symboles,
  et différent de l'actuel. Une fois un mot de passe provisoire changé, les autres écrans
  s'ouvrent de nouveau ;
- **Visite guidée** : **Lancer la visite**, et la case pour qu'elle s'ouvre à la prochaine
  connexion sur ce navigateur.

Votre rôle ne se change pas ici : demandez à un administrateur.

## Assistant

Menu **Assistant**, ouvert à tous, même sans compte. Le même assistant se trouve en bas du
panneau d'aide (bouton **?**), sur chaque écran.

![Assistant](captures/react/assistant-documents-bureau.png)

Tapez une question puis **Demander** (<kbd>Entrée</kbd> ; <kbd>Maj</kbd>+<kbd>Entrée</kbd> passe
à la ligne). L'assistant ne répond **qu'à partir d'une source**, toujours affichée ; s'il ne
trouve rien, il le dit. Il cherche à l'un de ces quatre endroits, et dit lequel et pourquoi :

- **Documents** : le texte des rapports. Une question qui cite un rapport (« rapport n° 12 »)
  ne cherche que dans celui-ci. Chaque source indique le fichier, le type de diagnostic et la
  page, avec les mots trouvés surlignés ; son lien ouvre la fiche (ou la revue, pour un relecteur
  et un rapport à revoir) **sur la page du passage, encadré en pointillés** ;
- **Aide** : les sections de ce guide, avec un lien vers la section ;
- **Chiffres** : la question est traduite en requête comme sur **Interroger** (tableau, SQL
  affiché) ; **Ouvrir dans Questions** la reprend avec toutes les options ;
- **Chiffres + documents** : la question choisit des documents **et** demande ce qu'ils disent
  (« Les DPE classés G à Valbrune : que disent leurs recommandations ? »). La sélection est faite
  d'abord par une requête (tableau numéroté L1, L2…, SQL affiché), puis les passages sont
  cherchés **uniquement dans les documents de ce tableau** ; chaque source dit de quelle ligne du
  tableau vient son document. Si aucun document ne correspond, ou si leur texte ne parle pas de
  ce que vous cherchez, l'assistant le dit.

![Chiffres + documents](captures/react/assistant-combinee-bureau.png)

Si l'endroit choisi ne convient pas, cliquez sur **Documents**, **Aide**, **Chiffres** ou
**Chiffres + documents** sous la réponse : la même question y est posée. Quand une réponse est rédigée, chaque phrase est suivie
des numéros de ses sources (cliquez pour les voir) : **[2]** pour un passage, **[L2]** pour une
ligne du tableau ; une phrase sans source est retirée. Sans clé d'IA, l'assistant ne rédige
pas : il montre le tableau et les passages.

**Voir dans la page**, sous un passage, ouvre sur place la page du PDF avec le passage encadré
en pointillés ; **Masquer la page** la referme.

La recherche dans le texte trouve les mots de la question (« isolés » trouve « isolation »).
Quand la recherche par le sens est active (c'est le cas dans l'installation Docker), elle
reclasse aussi les passages proches par le sens ; elle ne répond jamais seule : sans mot de la
question dans les documents, l'assistant dit qu'il ne trouve pas.

La conversation reste affichée tant que vous restez sur la page ; rien n'est enregistré.

Ce guide est aussi consultable dans l'application : page **Guide utilisateur** (lien depuis
l'assistant).

## Questions fréquentes

### Je ne vois pas les menus Dépôt, Revue ou Administration

Ils dépendent de votre rôle : Dépôt et Revue pour les relecteurs et administrateurs,
Administration pour les administrateurs. Vérifiez que vous êtes connecté (votre nom en haut à
droite). Pour changer de rôle, demandez à un administrateur.

### Mon fichier est refusé au dépôt

Le motif est affiché sur la ligne du fichier. Causes courantes :

- plus de **50 Mo** : réduisez-le ou découpez-le ;
- ancien Word **.doc** : enregistrez-le en .docx ;
- ni PDF ni Word : seuls PDF et .docx sont acceptés ;
- fichier **déjà en cours de traitement** : attendez la fin du traitement, puis redéposez.

### Mon fichier est marqué « Déjà connu »

Le même fichier (au bit près) a déjà été traité : il n'est pas retraité, pour éviter les
doublons. Le message indique le numéro du rapport existant.

### Mon PDF contenait plusieurs diagnostics : où sont-ils ?

Il a été découpé en un rapport par diagnostic. Le résultat du dépôt liste les rapports créés
avec leurs pages ; chacun apparaît aussi dans le suivi. Voir
[Dossiers multi-diagnostics](#dossiers-multi-diagnostics-liasses).

### Un rapport est « en Erreur »

C'est un problème technique. Le message est affiché sur la fiche du rapport. Un administrateur
peut le relancer (fiche → **Relancer le rapport en erreur**, avec un motif). Vous pouvez aussi
redéposer le fichier.

### Un rapport reste « Extraction en cours » longtemps

Regardez **Santé du système** sur le tableau de bord : si un worker est signalé silencieux, les
rapports n'avancent plus ; prévenez un administrateur. Regardez aussi la progression : un
plafond d'extractions par minute peut ralentir volontairement un gros lot.

### Je ne peux pas décider sur un rapport en revue

Un collègue l'a ouvert (verrou de 15 minutes). Attendez, choisissez un autre rapport, ou
**reprenez le verrou** si vous devez décider à sa place (la reprise est journalisée).

### Le bouton « Enregistrer la décision » reste grisé

Chaque désaccord doit avoir une décision, et vous devez avoir le verrou de revue.

### Un champ est vide dans une réponse

Un champ vide signifie « non renseigné dans le rapport », pas « absent » ni « négatif ». Sur un
scan, un verdict illisible est volontairement laissé vide plutôt que deviné.

### Ma question ne donne aucun résultat

Vérifiez « ce qui a été compris ». Essayez les valeurs proches proposées, cochez les autres
écritures proposées, ou utilisez le **mode expert**. Une question refusée affiche son motif.

### Je ne vois pas la page du document, seulement du texte

C'est un document Word : il ne s'affiche pas page par page. Téléchargez-le pour voir sa mise en
page.

### Une valeur est « non retrouvée dans le document »

DiagBase n'a pas trouvé où cette valeur est écrite (fréquent sur un scan de mauvaise qualité).
Vérifiez-la en lisant le document ; en revue, corrigez-la si besoin.

### J'ai oublié mon mot de passe

Demandez à un administrateur de le réinitialiser : vous recevrez un mot de passe provisoire à
changer dans **Mon compte**.

### La visite guidée ne s'ouvre plus (ou s'ouvre à chaque fois)

Elle ne s'ouvre d'elle-même qu'une fois par compte et par navigateur. Réglez ce comportement dans
**Mon compte** → **Visite guidée**. Si le navigateur bloque l'enregistrement de données locales,
elle ne s'ouvre jamais d'elle-même : lancez-la depuis **Mon compte**.
