// Contextual help of every screen (issue #129), by route path: the keys are the `path` of the
// <Route> elements in App.tsx. A test fails if a routed screen has no entry here.
import { matchPath } from "react-router";
import { aideAdmin } from "./admin";
import { aideCompte } from "./compte";
import { aideConnexion } from "./connexion";
import { aideDepot } from "./depot";
import { aideQuestions } from "./questions";
import { aideRapport } from "./rapport";
import { aideRevue } from "./revue";
import { aideRevueFile } from "./revueFile";
import { aideSuivi } from "./suivi";
import { aideTableau } from "./tableau";
import type { AideEcran } from "./types";

export const AIDES: Record<string, AideEcran> = {
  connexion: aideConnexion,
  "tableau-de-bord": aideTableau,
  suivi: aideSuivi,
  "rapports/:id": aideRapport,
  questions: aideQuestions,
  depot: aideDepot,
  revue: aideRevueFile,
  "revue/:id": aideRevue,
  admin: aideAdmin,
  compte: aideCompte,
};

/** The help of the screen shown at `pathname` (e.g. "/rapports/12"), or null if it has none. */
export function aidePour(pathname: string): AideEcran | null {
  for (const [chemin, aide] of Object.entries(AIDES)) {
    if (matchPath("/" + chemin, pathname)) return aide;
  }
  return null;
}

/** Until the assistant arrives (#133), the panel ends with a link to the user guide. */
export const LIEN_GUIDE = "/api/aide/guide-utilisateur";
