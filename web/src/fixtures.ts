// Synthetic API answers shared by the tests (fictitious data only).
import type {
  DomaineInfo,
  EcranRevue,
  ListeDomaines,
  EntreeRevue,
  RapportDetail,
  RapportResume,
  ScoreExplique,
  Triage,
} from "./api/client";
import type { JourActivite } from "./accueil/Courbe";

export const RELECTEUR = {
  login: "relecteur",
  nom: "Relecteur démo",
  role: "relecteur",
  authentifie: true,
  connexion_requise: false,
  mdp_a_changer: false,
};

/** Zones and confidence of three fields (#105): one doubtful framed on page 1, one sure on
 * page 2, one to check that was not found in the document. A4 page = 595 x 842 points. */
const A4 = { largeur_page: 595, hauteur_page: 842 };
export const POSITIONS: RapportDetail["positions"] = {
  "diagnostiqueur.raison_sociale": [{ page: 1, x0: 72, top: 100, x1: 220, bottom: 114, ...A4 }],
  "resultat.classe_energie": [{ page: 2, x0: 300, top: 400, x1: 330, bottom: 420, ...A4 }],
};
export const CONFIANCES: RapportDetail["confiances"] = {
  "resultat.classe_energie": { niveau: "sure", raisons: [], libelle: "Classe énergie", valeur: "D" },
  "bien.ville": {
    niveau: "a_verifier",
    raisons: ["Lue par OCR."],
    libelle: "Ville du bien",
    valeur: "Valbrune",
  },
  "diagnostiqueur.raison_sociale": {
    niveau: "douteuse",
    raisons: ["En désaccord avec la référence."],
    libelle: "Raison sociale du diagnostiqueur",
    valeur: "Diag. Hirondelle",
  },
};

export function resume(id: number, over: Partial<RapportResume> = {}): RapportResume {
  return {
    id,
    fichier: `rapport_${String(id).padStart(4, "0")}.pdf`,
    format: "pdf",
    statut: "REVIEW_REQUIRED",
    type: "DPE",
    domaine: "immobilier",
    score: 52,
    retry_structure: 0,
    retry_donnees: 1,
    depose_le: "2026-12-05T10:00:00",
    depose_par: "relecteur",
    maj_le: "2026-12-05T10:05:00",
    nb_desaccords: 1,
    erreurs_bloquantes: [],
    verrou_par: null,
    ocr: false,
    cout_ia: 0.01,
    message: null,
    tiers: null,
    montant: null,
    ...over,
  };
}

export function detail(id: number): RapportDetail {
  return {
    ...resume(id),
    liasse: null,
    bien: {
      adresse: "12 rue des Tilleuls",
      code_postal: "99001",
      ville: "Valbrune",
      lot: "12",
      type_bien: "APPARTEMENT",
      annee_construction: 1975,
      surface: 64,
      reference_cadastrale: "VB 0042",
    },
    extrait_justificatif: "Classe énergie : D (230 kWh/m²/an)",
    alertes: [],
    json_extrait: { type_diagnostic: "DPE" },
    evaluation: {},
    neutralisations: [],
    diagnostics: [],
    journal: [
      {
        horodatage: "2026-12-05T10:00:00",
        evenement: "transition",
        transition: "∅ → DISCOVERED",
        etat_avant: null,
        etat_apres: "DISCOVERED",
        acteur: "relecteur",
        detail: "dépôt",
      },
      {
        horodatage: "2026-12-05T10:05:00",
        evenement: "transition",
        transition: "PARSED → REVIEW_REQUIRED",
        etat_avant: "PARSED",
        etat_apres: "REVIEW_REQUIRED",
        acteur: "worker",
        detail: "score 52 sous le seuil",
      },
    ],
    nb_pages: 2,
    positions: POSITIONS,
    lectures: [],
    confiances: CONFIANCES,
    champs: [],
    listes: [],
  };
}

export const SCORE: ScoreExplique = {
  rapport_id: 1,
  score: 52,
  seuil: 60,
  valide: false,
  synthese: "Score 52/100, sous le seuil de 60 : le rapport n'est pas validable en l'état.",
  criteres: [
    {
      code: "concordance_reference",
      libelle: "Concordance avec la référence",
      poids: 30,
      applicable: true,
      poids_effectif: 40,
      points: 20,
      points_perdus: 20,
      nb_controles: 2,
      nb_reussis: 1,
      raison: "1/2 contrôles réussis, 20 point(s) perdu(s) : Diagnostiqueur connu (inconnu).",
      champs_en_cause: ["diagnostiqueur.raison_sociale"],
      champs_en_cause_libelles: ["raison sociale du diagnostiqueur"],
      controles: [
        {
          libelle: "Diagnostiqueur connu",
          reussi: false,
          neutralise: false,
          points_perdus: 20,
          detail: "inconnu",
          champs: ["diagnostiqueur.raison_sociale"],
          champs_libelles: ["raison sociale du diagnostiqueur"],
        },
        {
          libelle: "Ville connue",
          reussi: true,
          neutralise: false,
          points_perdus: 0,
          detail: "",
          champs: ["bien.ville"],
          champs_libelles: ["ville du bien"],
        },
      ],
    },
    {
      code: "mesures",
      libelle: "Mesures cohérentes",
      poids: 20,
      applicable: false,
      poids_effectif: 0,
      points: 0,
      points_perdus: 0,
      nb_controles: 0,
      nb_reussis: 0,
      raison: "Non applicable : aucun contrôle de ce critère ne s'applique à ce rapport.",
      champs_en_cause: [],
      champs_en_cause_libelles: [],
      controles: [],
    },
    {
      code: "completude",
      libelle: "Complétude",
      poids: 45,
      applicable: true,
      poids_effectif: 60,
      points: 37,
      points_perdus: 23,
      nb_controles: 5,
      nb_reussis: 3,
      raison: "3/5 contrôles réussis.",
      champs_en_cause: [],
      champs_en_cause_libelles: [],
      controles: [],
    },
  ],
  penalites: [{ motif: "date de visite dans le futur", points: 5 }],
  ajustement: 0,
  ajustement_motif: "",
  erreurs_bloquantes: ["Date de visite absente"],
  champs_en_cause: ["diagnostiqueur.raison_sociale"],
  champs_en_cause_libelles: ["raison sociale du diagnostiqueur"],
  version_moteur: "1",
  total_criteres: 57,
  total_penalites: 5,
  somme: 52,
  non_verifie_registre: [],
};

export function entree(id: number, rang: number, impact: number): EntreeRevue {
  return { ...resume(id), rang, impact, en_revue_depuis: "2026-12-05T10:05:00" };
}

export function ecran(id: number, over: Partial<EcranRevue> = {}): EcranRevue {
  return {
    rapport_id: id,
    fichier: `rapport_${String(id).padStart(4, "0")}.pdf`,
    format: "pdf",
    statut: "REVIEW_REQUIRED",
    type: "DPE",
    raison: "données",
    score: 52,
    retry_structure: 0,
    retry_donnees: 1,
    message_erreur: null,
    erreurs_bloquantes: [],
    criteres: [],
    penalites: [],
    desaccords: [
      {
        champ: "diagnostiqueur.raison_sociale",
        valeur_ia: "Diag. Hirondelle",
        valeur_reference: "Diagnostics Hirondelle",
        critere: "concordance_reference",
        message: "Le document indique « Diag. Hirondelle », la référence « Diagnostics Hirondelle ».",
        reference: null,
        extrait: "Société : Diag. Hirondelle",
        alias_possible: true,
      },
    ],
    champs: [
      {
        champ: "type_diagnostic",
        valeur: "DPE",
        extrait: null,
        en_desaccord: false,
        modifiable: false,
      },
      {
        champ: "bien.ville",
        valeur: "Valbrune",
        extrait: "Ville : Valbrune",
        en_desaccord: false,
        modifiable: true,
      },
    ],
    extrait_justificatif: null,
    alertes: [],
    verrou_par: null,
    choix: {},
    nb_pages: 2,
    positions: POSITIONS,
    lectures: [],
    confiances: CONFIANCES,
    ...over,
  };
}

/** The queue grouped by cause: two reports share one, one of them open by a colleague. */
export const TRIAGE: Triage = {
  groupes: [
    {
      champ: "diagnostiqueur.raison_sociale",
      valeur_ia: "Diag. Hirondelle",
      valeur_reference: "Diagnostics Hirondelle",
      alias_possible: true,
      rapports: [7, 2],
      nb: 2,
      verrouilles: 1,
    },
  ],
  verdicts_illisibles: [],
  structure_inexploitable: [9],
  autres_causes: [],
};

/** The four domains of the demo (`GET /api/domaines`), counters at zero. */
function domaine(code: string, libelle: string, types: [string, string][]): DomaineInfo {
  return {
    code,
    libelle,
    types: types.map(([c, court]) => ({
      code: c,
      libelle: court,
      libelle_court: court,
      archetype: "valeur",
    })),
    nb_rapports: 0,
    compteurs: {},
  };
}

export const DOMAINES: ListeDomaines = {
  domaines: [
    domaine("immobilier", "Diagnostics immobiliers", [["DPE", "DPE"], ["AMIANTE", "Amiante"]]),
    domaine("factures", "Factures fournisseurs", [["FACTURE", "Facture"], ["AVOIR", "Avoir"]]),
    domaine("baux", "Baux de location", [["BAIL_VIDE", "Bail vide"]]),
    domaine("controle_technique", "Contrôles techniques automobiles", [
      ["CT_PERIODIQUE", "Contrôle périodique"],
    ]),
  ],
  nb_rapports: 0,
  sans_domaine: 0,
};

/** Activity of the last 30 days up to 23 Dec 2026: nothing but the given last values. */
export function activite(
  derniers: Partial<JourActivite>[] = [],
  autres: Partial<JourActivite> = {},
): JourActivite[] {
  return Array.from({ length: 30 }, (_, i) => ({
    jour: new Date(Date.UTC(2026, 10, 24 + i)).toISOString().slice(0, 10),
    deposes: 0,
    verses: 0,
    en_revue: 0,
    ...(derniers[i - (30 - derniers.length)] ?? autres),
  }));
}
