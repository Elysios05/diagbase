import type { AideEcran } from "./types";

export const aideRevue: AideEcran = {
  titre: "Relire un rapport",
  intro:
    "Comparez ce que DiagBase a lu avec le document, puis tranchez chaque désaccord. Le système retient vos corrections pour les rapports suivants.",
  etapes: [
    {
      texte:
        "« Confiance par champ » liste les valeurs lues, les plus douteuses d'abord. Cliquez sur un champ pour voir où il est écrit.",
      cible: "revue-confiance",
      siAbsente: "Visible pour un document PDF dont les zones sont connues.",
    },
    {
      texte: "Le document s'affiche page par page ; la zone du champ choisi est encadrée.",
      cible: "revue-document",
    },
    {
      texte:
        "« Deux lectures en désaccord » : lisez le document, puis reprenez l'une des deux valeurs ou saisissez la bonne. Rien n'est choisi pour vous.",
      cible: "revue-lectures",
      siAbsente: "Visible quand la double lecture est active et que les deux lectures diffèrent.",
    },
    {
      texte:
        "Pour chaque désaccord avec la référence, choisissez une des quatre décisions ; corrigez au besoin un champ dans « Tous les champs extraits ».",
      cible: "revue-decisions",
    },
    {
      texte: "« Enregistrer la décision » valide vos choix ; « Rapport suivant » enchaîne.",
      cible: "revue-enregistrer",
      siAbsente: "Absent quand l'extraction n'a rien produit : utilisez les autres actions.",
    },
    {
      texte:
        "« Autres actions » : forcer la validation, rejeter, reclasser, relancer l'extraction ou libérer le rapport sans décider.",
      cible: "revue-actions",
    },
  ],
  fonctions: [
    "À l'ouverture, le rapport vous est réservé (verrou de 15 minutes) : les collègues ne peuvent pas décider en même temps.",
    "Une décision qui corrige d'autres rapports l'annonce : « N autres rapports corrigés… ».",
    "Chaque décision est enregistrée dans le journal du rapport, avec votre nom.",
  ],
  avertissement:
    "Forcer, rejeter et relancer l'extraction sont confirmés avant d'agir. Forcer verse les données malgré le score ; rejeter n'en verse aucune.",
  faq: [
    {
      question: "Pourquoi le bouton « Reprendre » manque-t-il parfois ?",
      reponse:
        "Rien n'a été lu ou la valeur a pu être arrondie : recopiez-la du document. Si la case manque aussi, la ligne (défaillance, risque…) n'existe pas dans l'extraction ou y est en double : passez par « Autres actions ».",
    },
    {
      question: "Quelle décision choisir ?",
      reponse:
        "« Garder la référence et mémoriser la variante » si le document écrit autrement la même chose (« St » pour « Saint »). « Garder le document » si la référence est fausse. « Ici seulement » pour un cas isolé.",
    },
    {
      question: "Pourquoi les boutons sont-ils grisés ?",
      reponse:
        "Il faut le verrou de revue pour décider. Si un collègue le tient, vous pouvez le reprendre : la reprise est journalisée.",
    },
    {
      question: "Que se passe-t-il si je rejette le rapport ?",
      reponse: "Rien n'est versé dans la base. Le fichier pourra être redéposé plus tard.",
    },
    {
      question: "Un champ est « Non retrouvé dans le document » : que faire ?",
      reponse:
        "Cherchez la valeur vous-même dans le document. Si elle n'y figure pas, laissez le champ vide : on n'invente pas une valeur.",
    },
    {
      question: "Le rapport n'a pas le bon type de diagnostic : que faire ?",
      reponse:
        "Utilisez « Reclasser » dans les autres actions : l'extraction recommence avec le bon type.",
    },
  ],
};
