# Guide utilisateur

DiagBase rassemble les diagnostics immobiliers (DPE, amiante, plomb, électricité, gaz…)
extraits automatiquement des rapports PDF, et répond en français à des questions comme
« quels lots de cet immeuble ont un DPE F ou G ? ».

## Se connecter

Sans compte, vous consultez et interrogez la base (rôle **Lecteur**). Déposer et réviser des
rapports demande un compte **Relecteur** ; l'administration, un compte **Administrateur**.
Comptes de démonstration : `lecteur`, `relecteur`, `admin` (mot de passe identique à
l'identifiant).

Votre nom, en haut à droite, ouvre **Mon compte** pour changer votre mot de passe (au moins
10 caractères, en mêlant lettres et chiffres ou symboles). Un compte créé ou réinitialisé par un
administrateur reçoit un mot de passe provisoire : un bandeau vous demande de le changer.

| Rôle | Peut |
|---|---|
| Lecteur | consulter le tableau de bord, le suivi, les rapports ; interroger ; exporter |
| Relecteur | en plus : déposer, réviser, relancer, rejeter, forcer une validation |
| Administrateur | en plus : seuil qualité, alias, doublons, standardisation, droits, archivage, sauvegarde, journal |

![Tableau de bord](captures/tableau-de-bord.png)

## Déposer des rapports

**Déposer** → choisissez un ou plusieurs PDF → « Déposer les fichiers ». Pour un lot
important, copiez les PDF dans le dossier surveillé indiqué sur la page.

- un fichier déjà traité est ignoré (même empreinte) ;
- un fichier en revue, rejeté ou en erreur est **remplacé** et relancé ;
- un fichier en cours de traitement est refusé (réessayez une fois traité).

## Suivre la file

**Suivi** liste les rapports avec leur état, leur score et leurs reprises
(structure / données). Le filtre « Action requise » montre ce qui attend un humain. La page
se met à jour toute seule.

| État | Signification |
|---|---|
| Déposé | en attente d'extraction |
| Extraction en cours, Extrait, Structuré, Validé | traitement automatique |
| Versé | les diagnostics sont dans la base |
| À revoir | une décision humaine est nécessaire |
| Erreur | le versement a échoué (technique) : relancez |
| Rejeté | écarté par un relecteur (le fichier peut être redéposé) |
| Archivé | versé, PDF déplacé aux archives |

Le détail d'un rapport montre le **score détaillé** (critère par critère), les erreurs
bloquantes, les diagnostics versés et tout le **journal** des transitions.

## Réviser

![Écran de revue](captures/revue.png)

**Revue** montre d'abord les **causes les plus fréquentes** : une même variante d'écriture
bloque souvent des dizaines de rapports. Vous pouvez décider une fois pour toute la cause.
« Commencer la revue » ouvre le premier rapport libre.

Sur l'écran de revue, le PDF est à gauche. À droite, chaque **désaccord** montre la valeur du
document, la valeur de la référence et l'extrait exact du PDF. Quatre décisions :

| Décision | Ce rapport | Les suivants |
|---|---|---|
| Garder la référence et mémoriser la variante | référence retenue | corrigés automatiquement |
| Garder la référence, ici seulement | référence retenue | rien |
| Garder le document et corriger la référence | valeur du document | la référence était mal écrite : corrigés aussi |
| Garder le document, ici seulement | valeur du document | critère neutralisé pour ce rapport |

« Enregistrer et passer au suivant » enregistre votre décision puis ouvre le rapport suivant.
Si votre décision a corrigé d'autres rapports, un message l'annonce : « N autres rapports
corrigés grâce à votre décision ». Si cette correction des autres rapports échoue, votre
décision reste enregistrée et le message le dit.

Autres actions : corriger un champ à la main (tableau « Tous les champs extraits »),
**forcer la validation** (motif obligatoire ; les erreurs techniques bloquent toujours),
**relancer l'extraction**, **rejeter** (motif obligatoire). Raccourcis : touches
<kbd>1</kbd> à <kbd>4</kbd> pour la décision du désaccord sélectionné, <kbd>Ctrl</kbd> +
<kbd>Entrée</kbd> pour enregistrer.

Un rapport ouvert par un collègue est verrouillé (15 minutes) ; vous pouvez reprendre la main,
la reprise est journalisée.

## Interroger en français

![Questions en français](captures/recherche.png)

**Interroger** → tapez votre question → « Poser la question ». Exemples :

- « Quels DPE sont classés F ou G à Valbrune ? »
- « Combien de diagnostics expirent dans 3 mois ? »
- « Diagnostics électricité avec anomalies »
- « Amiante présente par ville »

La réponse commence par **ce qui a été compris**. Si la base contient d'autres écritures de
la valeur demandée (« St-… » / « Saint-… »), elles vous sont **proposées** avec leur nombre de
lignes : cochez celles à inclure (tout décocher = exactement ce que vous avez écrit). Un
encadré indique la **complétude** : un champ vide signifie « non renseigné dans le rapport »,
pas « absent ». Une réponse vide propose des valeurs proches.

- **Exporter** en CSV (Excel français) ou Excel : le fichier contient la provenance
  (question, SQL, date, auteur).
- **Historique** : « Rejouer le même SQL » relance exactement la même requête, sans l'IA.
- **Mode expert** : filtres colonne / opérateur / valeur, sans IA, même contrôle de sécurité.

Une requête refusée l'est avec son motif (par exemple « Seules les requêtes SELECT sont
autorisées »).

## Administrer

**Administration** : auto-test (lecture seule), seuil de validation automatique (40 à 100),
alias appris (avec leur nombre d'utilisations, supprimables), biens en double probable et
fusion, standardisation d'une valeur (aperçu du nombre de lignes, puis application, qui crée
aussi un alias), comptes (créer un compte avec un mot de passe provisoire, changer son rôle, le
désactiver ou le réactiver, réinitialiser son mot de passe ; le dernier administrateur actif ne
peut être ni rétrogradé ni désactivé), archivage, sauvegarde JSON, journal.

## Types de diagnostic

DPE, amiante, plomb (CREP), électricité, gaz, termites, état des risques et pollutions (ERP :
risques auxquels le bien est exposé, zone de sismicité, potentiel radon ; valable 6 mois) et
mesurage Carrez (superficie privative ; validité illimitée tant que le lot n'est pas modifié).
Pour les questions : « ERP à Valbrune », « surfaces Carrez », « termites présents ».
