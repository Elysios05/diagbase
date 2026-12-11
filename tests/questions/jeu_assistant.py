"""Synthetic material for the assistant tests: a guide, passages of fictitious reports, and the
30 reference questions (10 help, 10 documents, 10 figures) with their expected route and source.

Everything here is invented (towns, reports, wording).
"""

from __future__ import annotations

from diagbase.assistant.passages import PassageMemoire

GUIDE = """# Guide utilisateur

DiagBase rassemble les diagnostics immobiliers extraits des rapports PDF.

## Se connecter

Sans compte, vous consultez la base (rôle **Lecteur**). Comptes de démonstration : `lecteur`,
`relecteur`, `admin`.

### Changer de mot de passe

Ouvrez **Compte** puis « Changer le mot de passe ». Le nouveau mot de passe compte au moins
12 caractères.

## Déposer des rapports

**Déposer** → choisissez un ou plusieurs PDF → « Déposer les fichiers ».

- un fichier déjà traité est ignoré (même empreinte) ;
- un fichier en cours de traitement est refusé.

### Dossier surveillé

Pour un lot important, copiez les PDF dans le dossier surveillé indiqué sur la page.

## Suivre la file

**Suivi** liste les rapports avec leur état et leur score. Le filtre « Action requise » montre
ce qui attend un humain.

| État | Signification |
|---|---|
| À revoir | une décision humaine est nécessaire |
| Erreur | le versement a échoué : relancez |

## Réviser

**Revue** montre d'abord les causes les plus fréquentes.

### Décider une cause

Une même variante d'écriture bloque souvent des dizaines de rapports : décidez une fois pour
toute la cause, les rapports suivants en profitent.

### Corriger un champ

Cliquez sur le champ, saisissez la valeur lue sur le PDF ; la zone du document est surlignée.

### Rejeter un rapport

« Rejeter » écarte le rapport ; le fichier peut être redéposé ensuite.

## Interroger en français

Tapez votre question, par exemple « combien de DPE classés G à Valbrune ? ». DiagBase affiche
ce qu'il a compris et le SQL exécuté.

### Mode expert

Le mode expert construit la requête avec des filtres, sans IA : colonne, opérateur, valeur.

### Exporter les résultats

Le bouton « Exporter » télécharge le résultat en CSV ou en XLSX.

```
## Ceci n'est pas un titre (bloc de code)
```

## Administrer

### Seuil qualité

L'administrateur règle le seuil de score sous lequel un rapport part en revue.

### Sauvegarde

« Sauvegarder » crée une copie de la base ; la restauration se fait en ligne de commande.
"""

PASSAGES = [
    PassageMemoire(1, 12, 3, "Combles perdus : isolation des combles en laine de verre, 20 cm."),
    PassageMemoire(2, 12, 4, "Plancher bas du séjour : aucune isolation constatée."),
    PassageMemoire(
        3, 12, 6, "Recommandation : remplacer la chaudière fioul par une pompe à chaleur."
    ),
    PassageMemoire(
        4,
        7,
        2,
        "Dalles de sol vinyle-amiante dans la cuisine : présence d'amiante, état de "
        "conservation EP (évaluation périodique).",
    ),
    PassageMemoire(5, 7, 5, "Conduit de fibres-ciment en toiture : matériau non dégradé."),
    PassageMemoire(
        6, 21, 2, "Tableau électrique : absence de dispositif différentiel 30 mA, anomalie B3."
    ),
    PassageMemoire(7, 21, 3, "Prises de la salle d'eau sans liaison équipotentielle."),
    PassageMemoire(
        8,
        33,
        4,
        "Peintures des menuiseries du couloir : concentration en plomb 1,8 mg/cm², classe 2.",
    ),
    PassageMemoire(9, 33, 7, "Facteur de dégradation du bâti : aucun relevé."),
    PassageMemoire(10, 45, 2, "Indices d'infestation de termites dans la charpente du garage."),
    PassageMemoire(11, 45, 3, "Les bois de la véranda ne présentent pas d'indice d'insectes."),
    PassageMemoire(12, 58, 2, "Robinet de gaz de la cuisinière non accessible, anomalie A1."),
    PassageMemoire(13, 58, 3, "Tuyau d'alimentation gaz souple dont la date limite est dépassée."),
    PassageMemoire(
        14,
        64,
        1,
        "Zone de sismicité 2 (faible) ; commune exposée au retrait-gonflement des argiles.",
    ),
    PassageMemoire(15, 70, 2, "Ventilation des pièces humides : bouches d'extraction encrassées."),
]

# (question, route, expected source): anchor of the guide section, or (report, page).
AIDE: list[tuple[str, str, str]] = [
    ("Comment changer mon mot de passe ?", "aide", "changer-de-mot-de-passe"),
    ("Comment déposer des rapports PDF ?", "aide", "déposer-des-rapports"),
    ("Où copier un gros lot de PDF dans le dossier surveillé ?", "aide", "dossier-surveillé"),
    ("Comment exporter les résultats en XLSX ?", "aide", "exporter-les-résultats"),
    ("À quoi sert le mode expert ?", "aide", "mode-expert"),
    ("Comment rejeter un rapport ?", "aide", "rejeter-un-rapport"),
    ("Comment corriger un champ pendant la revue ?", "aide", "corriger-un-champ"),
    ("Où régler le seuil qualité ?", "aide", "seuil-qualité"),
    ("Comment faire une sauvegarde de la base ?", "aide", "sauvegarde"),
    ("Je n'arrive pas à voir le filtre Action requise du suivi", "aide", "suivre-la-file"),
]
DOCUMENTS: list[tuple[str, str, tuple[int, int]]] = [
    ("Que dit le rapport n° 12 sur les combles ?", "documents", (12, 3)),
    ("Rapport 12 : quelle recommandation pour la chaudière ?", "documents", (12, 6)),
    ("Que dit le rapport n°7 sur les dalles de sol ?", "documents", (7, 2)),
    ("Dans les rapports, où est-il question de termites dans la charpente ?", "documents", (45, 2)),
    ("Que dit le rapport 21 sur le tableau électrique ?", "documents", (21, 2)),
    ("Que mentionne le document 33 sur les peintures au plomb ?", "documents", (33, 4)),
    ("Selon les rapports, quel tuyau de gaz a une date limite dépassée ?", "documents", (58, 3)),
    ("Que disent les documents sur la sismicité et les argiles ?", "documents", (64, 1)),
    ("Est-il indiqué que les bouches d'extraction sont encrassées ?", "documents", (70, 2)),
    ("Que dit le rapport 7 sur le conduit en fibres-ciment ?", "documents", (7, 5)),
]
SQL: list[str] = [
    "Combien de DPE F ou G ?",
    "Combien de diagnostics à Valbrune ?",
    "Liste des diagnostics amiante",
    "Quels DPE sont classés G ?",
    "Nombre de diagnostics par type",
    "Combien de diagnostics plomb ?",
    "Quels diagnostics expirent dans les 6 prochains mois ?",
    "Répartition des diagnostics par ville",
    "Combien de maisons ont un diagnostic termites ?",
    "Diagnostics électricité avec anomalies",
]

NON_TROUVEES = [
    "Que dit le rapport n° 12 sur la piscine ?",
    "Que disent les documents sur l'ascenseur ?",
]
