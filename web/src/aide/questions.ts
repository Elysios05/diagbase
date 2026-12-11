import type { AideEcran } from "./types";

export const aideQuestions: AideEcran = {
  titre: "Interroger la base",
  intro:
    "Posez une question en français : DiagBase la traduit en requête, l'exécute en lecture seule et affiche le tableau des résultats.",
  etapes: [
    {
      texte:
        "Tapez votre question, ou cliquez sur un exemple, puis « Poser la question ». Des suggestions apparaissent pendant la frappe.",
      cible: "questions-champ",
    },
    {
      texte:
        "La réponse commence par ce qui a été compris, puis la complétude (les cases vides) et le tableau.",
      cible: "questions-reponse",
      siAbsente: "Apparaît après une question.",
    },
    {
      texte: "Exportez le résultat en CSV ou en Excel : le fichier indique la question et la date.",
      cible: "questions-export",
      siAbsente: "Apparaît sous une réponse.",
    },
    {
      texte:
        "« Mode expert » filtre par colonne, opérateur et valeur, sans passer par l'IA (6 filtres au plus).",
      cible: "questions-expert",
    },
    {
      texte:
        "« Historique » garde vos dernières questions ; « Rejouer le même SQL » relance exactement la même requête. Sans compte, il n'y a pas d'historique.",
      cible: "questions-historique",
    },
  ],
  fonctions: [
    "Toute requête est contrôlée avant d'être exécutée : seule la lecture est permise, jamais la modification.",
    "Le tableau affiche 200 lignes au plus.",
    "« SQL exécuté », sous la réponse, montre la requête exacte.",
  ],
  faq: [
    {
      question: "Une case vide veut-elle dire « absent » ?",
      reponse:
        "Non : elle veut dire « non renseigné dans le rapport ». Le détail par colonne indique combien de lignes sont concernées.",
    },
    {
      question: "On me propose d'autres écritures de ma valeur : que faire ?",
      reponse:
        "La base contient aussi « St-… » ou « Saint-… », par exemple. Cochez celles à inclure ; tout décocher garde exactement ce que vous avez écrit.",
    },
    {
      question: "Aucun résultat : pourquoi ?",
      reponse:
        "La valeur cherchée n'existe peut-être pas telle quelle. Des valeurs proches sont alors proposées : cliquez sur l'une d'elles pour reformuler.",
    },
    {
      question: "Ma question est refusée : pourquoi ?",
      reponse:
        "La requête proposée ne respectait pas les règles de sécurité (par exemple, elle voulait modifier des données). Le motif est affiché : reformulez la question.",
    },
    {
      question: "« Rejouer » donne-t-il le même résultat qu'avant ?",
      reponse:
        "La même requête est relancée sans l'IA, sur les données d'aujourd'hui : le résultat peut avoir changé si de nouveaux rapports ont été versés.",
    },
  ],
};
