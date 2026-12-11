import type { AideEcran } from "./types";

export const aideConnexion: AideEcran = {
  titre: "Se connecter",
  intro:
    "Cet écran ouvre votre session. Sans compte, vous pouvez déjà consulter et interroger la base.",
  etapes: [
    {
      texte: "Saisissez votre identifiant et votre mot de passe, puis cliquez sur « Se connecter ».",
      cible: "connexion-formulaire",
    },
    {
      texte:
        "Sans compte, utilisez directement les liens du haut : tableau de bord, interroger, suivi.",
      cible: "navigation",
    },
  ],
  fonctions: [
    "Après la connexion, vous arrivez sur le tableau de bord.",
    "La session est gardée par le navigateur : « Se déconnecter », en haut à droite, la ferme.",
  ],
  faq: [
    {
      question: "J'ai oublié mon mot de passe : que faire ?",
      reponse:
        "Demandez à un administrateur de le réinitialiser. Vous recevrez un mot de passe provisoire, à remplacer dans « Mon compte ».",
    },
    {
      question: "Quels comptes existent dans la démonstration ?",
      reponse:
        "« lecteur », « relecteur » et « admin ». Le mot de passe est identique à l'identifiant.",
    },
    {
      question: "Que permet chaque rôle ?",
      reponse:
        "Un lecteur consulte et interroge. Un relecteur peut en plus déposer et relire des rapports. Un administrateur gère aussi les comptes, les doublons et les réglages.",
    },
  ],
};
