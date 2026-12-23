import type { AideEcran } from "./types";

export const aideRapport: AideEcran = {
  titre: "Détail d'un rapport",
  intro:
    "Cet écran montre tout ce que DiagBase sait d'un rapport : ce qui a été lu dans le document, son score qualité et son historique.",
  etapes: [
    {
      texte:
        "Le résumé donne l'état, le type de diagnostic, le score et le lien vers le document d'origine.",
      cible: "rapport-resume",
    },
    {
      texte: "Un rapport à revoir s'ouvre dans la revue avec « Relire ce rapport ».",
      cible: "rapport-relire",
      siAbsente: "Visible pour un relecteur, quand le rapport est à revoir.",
    },
    {
      texte:
        "« Actions sur le rapport » permet de le reclasser (mauvais type de diagnostic) ou, pour un administrateur, de relancer un rapport en erreur.",
      cible: "rapport-actions",
      siAbsente: "Visible pour un relecteur ou un administrateur, sur un rapport à revoir ou en erreur.",
    },
    {
      texte:
        "« Deux lectures en désaccord » montre les deux valeurs lues pour un même champ, et celle retenue une fois tranchée.",
      cible: "rapport-lectures",
      siAbsente: "Visible quand la double lecture a trouvé un désaccord.",
    },
    {
      texte: "« Le bien, d'après le document » reprend l'adresse et l'identité du bien lues dans le rapport.",
      cible: "rapport-bien",
    },
    {
      texte: "« Diagnostics versés » montre ce qui est entré dans la base.",
      cible: "rapport-diagnostics",
    },
    {
      texte:
        "Pour une facture, un bail ou un contrôle technique, « Ce qui a été lu dans le document » liste chaque champ et ses lignes (lignes de facture, locataires, défaillances) ; « non lu » signale un champ que l'IA n'a pas trouvé.",
      cible: "rapport-champs",
      siAbsente: "Visible pour un document d'un autre domaine que l'immobilier.",
    },
    {
      texte:
        "« Document » affiche la page et encadre l'endroit où chaque valeur est écrite ; les champs les plus douteux viennent en premier.",
      cible: "rapport-document",
      siAbsente: "Visible pour un document PDF déjà extrait.",
    },
    {
      texte: "« Score qualité expliqué » détaille, critère par critère, d'où vient le score.",
      cible: "rapport-score",
    },
    {
      texte: "« Journal » retrace chaque changement d'état, avec sa date et son auteur.",
      cible: "rapport-journal",
    },
    {
      texte:
        "« Historique des valeurs » montre chaque valeur modifiée depuis l'extraction : ancienne et nouvelle valeur, origine (revue, alias, fusion, relance, administrateur), auteur et motif.",
      cible: "rapport-historique",
    },
  ],
  fonctions: [
    "La page se met à jour toute seule tant que le rapport avance dans le traitement.",
    "Ouverte depuis l'assistant, la fiche affiche la page du passage cité et l'encadre en pointillés.",
    "Le serveur vérifie votre rôle pour chaque action, même si un bouton est affiché.",
  ],
  avertissement:
    "Reclasser un rapport le fait sortir de la revue : les saisies en cours sur ce rapport sont effacées et l'extraction recommence.",
  faq: [
    {
      question: "Pourquoi un champ est-il vide ?",
      reponse:
        "Le document ne le donne pas, ou il n'a pas pu être lu. DiagBase n'invente jamais une valeur absente du document.",
    },
    {
      question: "D'où vient le score qualité ?",
      reponse:
        "De contrôles automatiques : champs obligatoires présents, valeurs cohérentes, accord avec la référence. Sous le seuil, le rapport passe en revue.",
    },
    {
      question: "Le rapport vient d'une liasse : qu'est-ce que c'est ?",
      reponse:
        "Un seul PDF qui contenait plusieurs diagnostics. Il a été découpé au dépôt ; le lien « Ouvrir la liasse entière » montre le fichier d'origine.",
    },
    {
      question: "Comment voir où une valeur est écrite ?",
      reponse:
        "Dans « Document », cliquez sur un champ de la liste : sa page s'affiche et la zone est encadrée.",
    },
  ],
};
