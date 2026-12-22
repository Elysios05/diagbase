import type { AideEcran } from "./types";

export const aideSuivi: AideEcran = {
  titre: "Suivi des rapports",
  intro: "Cet écran liste les rapports déposés et montre où chacun en est.",
  etapes: [
    {
      texte:
        "Choisissez un domaine dans l'en-tête (Immobilier, Factures…) pour ne voir que ses documents ; « Tous » les montre tous. Le choix vaut pour tous les écrans et reste mémorisé dans ce navigateur.",
      cible: "domaine",
    },
    {
      texte:
        "Choisissez un état pour ne voir que ses rapports ; le nombre entre parenthèses compte les rapports de cet état. « Tous » enlève le filtre.",
      cible: "suivi-filtres",
    },
    {
      texte:
        "Cliquez sur le nom d'un fichier pour ouvrir le rapport : champs lus, score qualité expliqué et journal.",
      cible: "suivi-table",
    },
  ],
  fonctions: [
    "La liste se met à jour toute seule toutes les 5 secondes.",
    "Le filtre choisi reste dans l'adresse de la page : vous pouvez la garder en favori.",
  ],
  faq: [
    {
      question: "Que veulent dire les états ?",
      reponse:
        "Déposé, Extraction en cours, Extrait, Structuré et Validé : traitement automatique. Versé : les diagnostics sont dans la base. À revoir : une décision humaine est nécessaire. Erreur : problème technique. Rejeté : écarté par un relecteur. Archivé : versé, document rangé aux archives.",
    },
    {
      question: "Que signifie la colonne « Reprises » ?",
      reponse:
        "Le nombre de nouvelles tentatives automatiques : d'abord pour la structure du document, puis pour les données.",
    },
    {
      question: "Que veut dire l'étiquette « OCR » ?",
      reponse:
        "Le document était une image (un scan) : son texte a été obtenu par reconnaissance de caractères. Relisez-le avec plus d'attention.",
    },
    {
      question: "Un rapport est « en revue : … » : qu'est-ce que cela veut dire ?",
      reponse:
        "Un relecteur l'a ouvert et le tient pour le moment. Les autres relecteurs passent au suivant.",
    },
  ],
};
