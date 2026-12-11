import type { AideEcran } from "./types";

export const aideCompte: AideEcran = {
  titre: "Mon compte",
  intro: "Cet écran montre votre identité et vous permet de changer votre mot de passe.",
  etapes: [
    {
      texte: "Votre identifiant, votre nom et votre rôle. Seul un administrateur peut changer le rôle.",
      cible: "compte-identite",
      siAbsente: "Connectez-vous pour voir votre compte.",
    },
    {
      texte:
        "Saisissez le mot de passe actuel, puis deux fois le nouveau, et cliquez sur « Changer le mot de passe ».",
      cible: "compte-mot-de-passe",
      siAbsente: "Connectez-vous pour changer votre mot de passe.",
    },
    {
      texte: "« Lancer la visite » rejoue la présentation des écrans de votre rôle.",
      cible: "compte-visite",
      siAbsente: "Connectez-vous pour lancer la visite guidée.",
    },
  ],
  fonctions: [
    "Le serveur vérifie le mot de passe actuel et les règles du nouveau ; son refus s'affiche tel quel.",
    "Un mot de passe créé ou réinitialisé par un administrateur est provisoire : tant qu'il n'est pas changé, DiagBase n'ouvre que cet écran.",
  ],
  faq: [
    {
      question: "Mon nouveau mot de passe est refusé : pourquoi ?",
      reponse:
        "Il ne respecte pas les règles demandées, ou le mot de passe actuel est incorrect. Le message du serveur dit lequel.",
    },
    {
      question: "Comment ne plus voir la visite guidée à la connexion ?",
      reponse:
        "Décochez « Ouvrir la visite à la prochaine connexion sur ce navigateur ». Le réglage vaut pour ce navigateur seulement.",
    },
    {
      question: "Comment changer de rôle ?",
      reponse: "Demandez-le à un administrateur : il le change dans « Administration », section « Comptes et droits ».",
    },
  ],
};
