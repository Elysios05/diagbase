import type { AideEcran } from "./types";

export const aideAssistant: AideEcran = {
  titre: "Assistant",
  intro:
    "Posez une question en français : l'assistant cherche dans le texte des documents, dans le guide utilisateur ou dans la base, et ne répond qu'à partir d'une source.",
  etapes: [
    {
      texte:
        "Tapez votre question puis « Demander » (ou Entrée ; Maj+Entrée passe à la ligne).",
      cible: "assistant-champ",
    },
    {
      texte:
        "La réponse dit d'abord où l'assistant a cherché et pourquoi. Si ce n'est pas le bon endroit, cliquez sur Documents, Aide, Chiffres ou Chiffres + documents pour chercher ailleurs.",
      cible: "assistant-reponse",
      siAbsente: "Apparaît après une question.",
    },
    {
      texte:
        "Chaque source indique le fichier, le type de diagnostic et la page, avec les mots trouvés surlignés. Son lien ouvre le rapport sur cette page, le passage encadré.",
      cible: "assistant-reponse",
      siAbsente: "Apparaît après une question.",
    },
  ],
  fonctions: [
    "Une question qui cite un rapport (« rapport n° 12 ») ne cherche que dans ce rapport.",
    "Une question chiffrée (« combien », « liste », « moyenne ») est traduite en requête, comme sur l'écran Interroger.",
    "La conversation reste affichée tant que vous restez sur la page ; rien n'est enregistré.",
  ],
  faq: [
    {
      question: "L'assistant peut-il inventer une réponse ?",
      reponse:
        "Non : il ne montre que des extraits des documents ou du guide, ou le résultat d'une requête. S'il ne trouve rien, il le dit.",
    },
    {
      question: "Que signifient les numéros [1], [2] après une phrase ?",
      reponse:
        "Quand une réponse est rédigée, chaque phrase cite ses sources. Cliquez sur un numéro pour voir la source correspondante ; une phrase sans source est retirée.",
    },
    {
      question: "Il a cherché au mauvais endroit : que faire ?",
      reponse:
        "Cliquez sur Documents, Aide, Chiffres ou Chiffres + documents sous la réponse : la même question est posée à cet endroit.",
    },
    {
      question: "Pourquoi la revue s'ouvre-t-elle au lieu de la fiche ?",
      reponse:
        "Pour un relecteur, un rapport « À revoir » s'ouvre directement dans la revue, sur la page du passage.",
    },
  ],
};

export const aideGuide: AideEcran = {
  titre: "Guide utilisateur",
  intro: "Le guide complet de DiagBase, écran par écran.",
  etapes: [
    { texte: "Le sommaire mène à chaque grande partie du guide.", cible: "guide-sommaire" },
    {
      texte:
        "Les liens de l'assistant ouvrent le guide directement sur la bonne section.",
      cible: "guide-texte",
    },
  ],
  fonctions: ["Le guide est le même pour tous les rôles : il indique quel rôle permet quoi."],
  faq: [
    {
      question: "Je ne trouve pas ma réponse dans le guide",
      reponse:
        "Posez la question à l'assistant, en bas de ce panneau ou depuis le menu « Assistant ».",
    },
    {
      question: "Une capture ne correspond pas à mon écran",
      reponse:
        "Les menus suivent votre rôle : un bouton absent correspond à une action que votre rôle ne permet pas.",
    },
    {
      question: "Puis-je imprimer le guide ?",
      reponse: "Oui, avec la fonction d'impression du navigateur, depuis cette page.",
    },
  ],
};
