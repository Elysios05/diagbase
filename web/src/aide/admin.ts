import type { AideEcran } from "./types";

export const aideAdmin: AideEcran = {
  titre: "Administration",
  intro:
    "Cet écran, réservé aux administrateurs, sert à nettoyer les données, gérer les comptes et régler le système.",
  etapes: [
    {
      texte:
        "« Biens en double probable » : choisissez le bien à garder, regardez l'aperçu, puis confirmez la fusion.",
      cible: "admin-doublons",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "« Diagnostiqueurs en double probable » fonctionne de la même façon pour les diagnostiqueurs.",
      cible: "admin-diagnostiqueurs",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "« Historique des fusions » liste les fusions faites ; chacune peut être annulée.",
      cible: "admin-fusions",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte:
        "« Standardiser une valeur » remplace une écriture par une autre : prévisualisez le nombre de lignes, puis appliquez.",
      cible: "admin-standardisation",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "« Alias appris » montre les variantes retenues pendant la revue ; vous pouvez en supprimer.",
      cible: "admin-alias",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte:
        "« Références apprises » liste les diagnostiqueurs, biens, fournisseurs, centres et bailleurs ajoutés par la revue quand aucune référence n'est chargée : corrigez-les, retirez-les ou exportez-les en CSV.",
      cible: "admin-references",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "« Comptes et droits » : créer un compte, changer un rôle, désactiver, réinitialiser un mot de passe.",
      cible: "admin-comptes",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte:
        "« Réglages » : seuil qualité, plafond d'extractions par minute et délai d'alerte d'un worker silencieux.",
      cible: "admin-reglages",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "« Maintenance » : archiver les rapports versés et télécharger une sauvegarde.",
      cible: "admin-maintenance",
      siAbsente: "Réservé aux administrateurs.",
    },
  ],
  fonctions: [
    "Chaque modification est enregistrée dans le journal, avec votre nom.",
    "Le serveur refuse ces actions à tout autre rôle, même si quelqu'un appelle l'API directement.",
  ],
  avertissement:
    "Fusionner, standardiser, désactiver un compte et archiver modifient les données de tout le monde. Chaque action est confirmée avant d'agir ; seule une fusion peut être annulée ensuite.",
  faq: [
    {
      question: "Une fusion peut-elle être annulée ?",
      reponse:
        "Oui, depuis « Historique des fusions », tant que les données concernées n'ont pas changé depuis (et en annulant d'abord les fusions plus récentes qui en dépendent). Sinon, le serveur explique pourquoi il refuse.",
    },
    {
      question: "À quoi sert le seuil qualité ?",
      reponse:
        "Un rapport dont le score atteint le seuil est versé sans relecture ; en dessous, il passe en revue. Le seuil va de 40 à 100.",
    },
    {
      question: "Pourquoi ne puis-je pas rétrograder ce compte ?",
      reponse:
        "C'est le dernier administrateur actif : il ne peut être ni rétrogradé ni désactivé, sinon plus personne ne pourrait administrer.",
    },
    {
      question: "Que devient un rapport archivé ?",
      reponse:
        "Son fichier est déplacé vers le dossier d'archives ; ses diagnostics restent interrogeables.",
    },
    {
      question: "Que contient la sauvegarde ?",
      reponse:
        "Toutes les tables, alias et journal compris, dans un fichier JSON. En production, complétez-la par une sauvegarde de la base.",
    },
  ],
};
