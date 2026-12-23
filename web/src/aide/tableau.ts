import type { AideEcran } from "./types";

export const aideTableau: AideEcran = {
  titre: "Tableau de bord",
  intro:
    "La page d'accueil résume l'activité du domaine choisi en haut de l'écran : ce qui attend une décision, les chiffres clés, puis l'avancement du traitement et la santé du système. Sa couleur et son illustration changent avec le domaine.",
  etapes: [
    {
      texte:
        "Les quatre chiffres du haut donnent l'essentiel. « À revoir » ouvre directement la liste des rapports qui attendent une personne. Le quatrième dépend du domaine : documents qui expirent sous 90 jours, ou rapports rejetés pour les factures (qui n'ont pas de validité). Les courbes montrent les 30 derniers jours ; « Voir l'activité jour par jour » donne les mêmes chiffres en tableau.",
      cible: "tableau-indicateurs",
    },
    {
      texte:
        "« À traiter en priorité » liste les premiers rapports de la file de revue, dans le même ordre que l'écran « Revue », avec ce qu'il reste à trancher. Pour les factures, le fournisseur et le montant affichés sont ceux lus dans le document : ils ne sont pas encore vérifiés.",
      cible: "accueil-priorites",
    },
    {
      texte:
        "À côté, un indicateur propre au domaine : classes énergie des DPE, montants par fournisseur, loyer moyen ou résultats des contrôles. Il ne compte que les documents versés. Dessous, les documents versés sont comptés par type (un même diagnostic reçu dans deux rapports compte une fois) ; pour les factures, ce bloc montre aussi les variantes de fournisseurs apprises par la revue.",
      cible: "accueil-domaine",
    },
    {
      texte:
        "« Progression de la pipeline » montre combien de rapports sont encore traités automatiquement et le temps restant estimé.",
      cible: "tableau-progression",
    },
    {
      texte:
        "« Dérive des scores » signale un type de diagnostic ou un diagnostiqueur dont le score qualité moyen baisse nettement.",
      cible: "tableau-derives",
    },
    {
      texte: "« Volumes par état » compte les rapports par état ; un clic ouvre le suivi filtré.",
      cible: "tableau-volumes",
    },
    {
      texte:
        "« Santé du système » vérifie le serveur et la base, et prévient si un worker ne donne plus signe de vie.",
      cible: "tableau-sante",
    },
    {
      texte: "Administrateurs : « Auto-test » contrôle l'installation, en lecture seule.",
      cible: "tableau-autotest",
      siAbsente: "Réservé aux administrateurs.",
    },
    {
      texte: "Administrateurs : « Journal récent » liste les dernières actions enregistrées.",
      cible: "tableau-journal",
      siAbsente: "Réservé aux administrateurs.",
    },
  ],
  fonctions: [
    "Les chiffres se mettent à jour tout seuls ; la progression est relue toutes les 5 secondes.",
    "Le coût IA (bloc « Coût IA estimé », en bas de page) est une estimation du prix des appels au modèle d'IA.",
  ],
  faq: [
    {
      question: "Que veut dire « Validés sans intervention » ?",
      reponse:
        "La part des rapports versés dans la base sans que personne n'ait eu à les relire, parce que leur score qualité dépassait le seuil.",
    },
    {
      question: "Un « Worker silencieux » est signalé : que faire ?",
      reponse:
        "Un worker ne donne plus signe de vie : les rapports risquent de ne plus avancer. Prévenez la personne qui administre le serveur.",
    },
    {
      question: "Comment changer le plafond d'extractions par minute ?",
      reponse:
        "Dans « Administration », section « Réglages ». Le tableau de bord ne fait que l'afficher.",
    },
    {
      question: "Pourquoi un rapport attend-il une personne ?",
      reponse:
        "Son score qualité est sous le seuil, ou un désaccord avec la référence doit être tranché. Il apparaît alors dans la revue.",
    },
  ],
};
