import type { AideEcran } from "./types";

export const aideRevueFile: AideEcran = {
  titre: "File de revue",
  intro:
    "Cet écran liste les rapports qui attendent une décision humaine, les plus utiles à traiter d'abord.",
  etapes: [
    {
      texte: "« Commencer la revue » ouvre le premier rapport que personne n'a ouvert.",
      cible: "revue-commencer",
      siAbsente: "Apparaît quand un rapport attend une décision.",
    },
    {
      texte:
        "« Causes les plus fréquentes » regroupe les rapports bloqués par une même cause : une seule décision peut tous les corriger.",
      cible: "revue-causes",
      siAbsente: "Apparaît quand un rapport attend une décision.",
    },
    {
      texte:
        "Le tableau donne le rang, la raison de la revue et l'impact : le nombre de rapports qu'une même décision corrigerait.",
      cible: "revue-file",
      siAbsente: "Apparaît quand un rapport attend une décision.",
    },
  ],
  fonctions: [
    "La file se met à jour toute seule toutes les 10 secondes.",
    "L'ordre de la file est rappelé au-dessus du tableau.",
  ],
  avertissement:
    "Une décision prise pour toute une cause s'applique d'un coup à tous les rapports concernés. Vérifiez l'exemple avant de confirmer.",
  faq: [
    {
      question: "Pourquoi ce rapport est-il en revue ?",
      reponse:
        "Son score qualité est sous le seuil, ou une valeur ne correspond pas à la référence. La colonne « Pourquoi en revue » le précise.",
    },
    {
      question: "Que veut dire « Ouvert par » ?",
      reponse:
        "Un collègue relit ce rapport en ce moment. Il le garde 15 minutes ; « Commencer la revue » passe au suivant.",
    },
    {
      question: "Que faire d'un résultat illisible sur le scan ?",
      reponse:
        "Ouvrez chaque rapport concerné et lisez la valeur sur le document : aucune décision groupée n'est proposée dans ce cas. Il se saisit avec « Corriger », y compris dans une liste (point de contrôle, matériau…). Sans case « Corriger », la ligne n'a pas pu être identifiée : relancez l'extraction, forcez la validation ou rejetez le rapport.",
    },
  ],
};
