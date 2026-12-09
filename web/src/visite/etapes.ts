// Steps of the guided tour, per role. PROVISIONAL TEXTS: to be validated by Alexandre (issue #27).
// Each role sees its own steps, which are the reader's steps plus the ones of its extra screens.
// The tour only describes screens; the server still decides what each role may do.

export type Etape = { titre: string; texte: string };

const LECTEUR: Etape[] = [
  {
    titre: "Bienvenue dans DiagBase",
    texte:
      "DiagBase rassemble les diagnostics immobiliers (DPE, amiante, plomb…) lus automatiquement dans des documents PDF ou Word. Cette visite dure une minute.",
  },
  {
    titre: "Tableau de bord",
    texte:
      "La page d'accueil résume l'activité : volumes par état, alertes et santé du système. Commencez ici pour voir si tout va bien.",
  },
  {
    titre: "Suivi",
    texte:
      "« Suivi » liste les rapports selon leur état. Ouvrez un rapport pour voir ses champs, son score qualité et son journal.",
  },
  {
    titre: "Interroger",
    texte:
      "« Interroger » répond à une question en français, par exemple « les biens avec un DPE F ». Le tableau peut être exporté en CSV ou Excel.",
  },
];

const RELECTEUR: Etape[] = [
  {
    titre: "Revue",
    texte:
      "« Revue » propose les rapports à relire, les plus urgents d'abord. Comparez avec le document, puis acceptez ou corrigez chaque champ. Le système retient vos corrections.",
  },
  {
    titre: "Dépôt",
    texte:
      "« Dépôt » sert à envoyer des documents PDF ou Word (.docx), par glisser-déposer. Le résultat s'affiche fichier par fichier ; le rapport apparaît ensuite dans le suivi.",
  },
];

const ADMIN: Etape[] = [
  {
    titre: "Administration",
    texte:
      "« Administration » permet de fusionner les doublons de biens, de standardiser des valeurs et de gérer les comptes et les rôles.",
  },
  {
    titre: "Réglages",
    texte:
      "Au même endroit : le seuil qualité, le plafond d'extractions par minute, le délai d'alerte « worker silencieux », l'archivage et la sauvegarde.",
  },
];

const FIN: Etape = {
  titre: "C'est tout",
  texte:
    "Vous pouvez relancer cette visite à tout moment depuis « Mon compte » (cliquez sur votre nom en haut à droite).",
};

/** The steps for a role (unknown roles get the reader's). */
export function etapesPourRole(role: string): Etape[] {
  const suite =
    role === "admin"
      ? [...RELECTEUR, ...ADMIN]
      : role === "relecteur"
        ? RELECTEUR
        : [];
  return [...LECTEUR, ...suite, FIN];
}
