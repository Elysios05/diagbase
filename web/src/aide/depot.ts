import type { AideEcran } from "./types";

export const aideDepot: AideEcran = {
  titre: "Déposer des rapports",
  intro: "Cet écran envoie des documents PDF ou Word (.docx) pour qu'ils soient lus automatiquement.",
  etapes: [
    {
      texte:
        "Glissez vos fichiers dans la zone, ou cliquez sur « Choisir des fichiers ». Retirez de la liste ceux que vous ne voulez pas envoyer.",
      cible: "depot-envoi",
    },
    {
      texte:
        "Laissez « Détection automatique » : le domaine de chaque document (immobilier, facture, bail, contrôle technique) est reconnu tout seul. Choisissez un domaine pour l'imposer à tous les fichiers envoyés.",
      cible: "depot-domaine",
    },
    {
      texte: "Cliquez sur « Déposer » : les fichiers partent un par un.",
      cible: "depot-deposer",
      siAbsente: "Apparaît quand au moins un fichier est choisi.",
    },
    {
      texte:
        "Le résultat s'affiche pour chaque fichier (Déposé, Remplacé, Déjà connu ou Refusé), avec un lien vers le rapport.",
      cible: "depot-resultat",
      siAbsente: "Apparaît après un envoi.",
    },
    {
      texte: "Pour un lot important, copiez plutôt les documents dans le dossier surveillé.",
      cible: "depot-dossier",
    },
  ],
  fonctions: [
    "Un fichier trop volumineux est signalé dès qu'il est choisi ; le serveur le refusera.",
    "Un PDF qui contient plusieurs diagnostics (une liasse) est découpé : un rapport par diagnostic.",
    "Le serveur vérifie le format, la taille et votre rôle pour chaque fichier.",
  ],
  avertissement:
    "Redéposer un fichier déjà en revue, rejeté ou en erreur le remplace : l'ancien est abandonné et l'extraction recommence.",
  faq: [
    {
      question: "Que veut dire « Déjà connu » ?",
      reponse:
        "Le même fichier (même contenu) a déjà été traité : il n'est pas déposé une seconde fois.",
    },
    {
      question: "Pourquoi un fichier est-il « Refusé » ?",
      reponse:
        "Format non accepté, fichier trop volumineux, ou fichier en cours de traitement. Le motif est affiché sur la ligne du fichier.",
    },
    {
      question: "Combien de temps avant de voir le rapport ?",
      reponse:
        "Quelques secondes à quelques minutes selon la file. Suivez son avancement dans « Suivi ».",
    },
    {
      question: "Un document scanné est-il accepté ?",
      reponse:
        "Oui : son texte est obtenu par reconnaissance de caractères (OCR). Le rapport porte alors l'étiquette « OCR ».",
    },
  ],
};
