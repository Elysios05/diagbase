// Administration screen: duplicates measured then merged after a preview, standardisation,
// aliases, accounts, threshold, maintenance. The server's answers are faked (fictitious data).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ApercuDiagnostiqueurs,
  ApercuFusion,
  DoublonsDiagnostiqueurs,
  Doublons,
  FusionHistorique,
  ListeAlias,
  ListeReferences,
  ListeUtilisateurs,
  Parametres,
} from "../api/client";
import { RELECTEUR } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const ADMIN = {
  ...RELECTEUR,
  login: "admin",
  nom: "Admin démo",
  role: "admin",
};

const DOUBLONS: Doublons = {
  nb_biens: 40,
  nb_groupes: 1,
  nb_biens_concernes: 2,
  groupes: [
    [
      {
        id: 3,
        adresse: "12 rue des Tilleuls",
        code_postal: "99001",
        ville: null,
        lot: "12",
        nb_diagnostics: 1,
      },
      {
        id: 8,
        adresse: "12 rue des Tilleul",
        code_postal: "99001",
        ville: "Valbrune",
        lot: "12",
        nb_diagnostics: 2,
      },
    ],
  ],
};

const FICHE = {
  adresse: "12 rue des Tilleuls",
  code_postal: "99001",
  ville: null,
  lot: "12",
  type_bien: "APPARTEMENT",
  annee_construction: 1975,
  surface: null,
  reference_cadastrale: null,
};

const APERCU: ApercuFusion = {
  source: {
    ...FICHE,
    id: 8,
    adresse: "12 rue des Tilleul",
    ville: "Valbrune",
    surface: 64,
    nb_diagnostics: 2,
  },
  cible_avant: { ...FICHE, id: 3, nb_diagnostics: 1 },
  cible_apres: {
    ...FICHE,
    id: 3,
    ville: "Valbrune",
    surface: 64,
    nb_diagnostics: 2,
  },
  champs_completes: ["bien.surface", "bien.ville"],
  diagnostics: [
    {
      id: 20,
      type_diagnostic: "DPE",
      date_visite: "2024-01-05",
      rapport_id: 21,
      action: "fusionne",
      rapport_conserve_id: 21,
    },
    {
      id: 22,
      type_diagnostic: "AMIANTE",
      date_visite: "2023-06-01",
      rapport_id: 23,
      action: "deplace",
      rapport_conserve_id: 23,
    },
  ],
  deplaces: 1,
  fusionnes: 1,
};

const FUSION: FusionHistorique = {
  id: 7,
  entite: "bien",
  source_id: 8,
  cible_id: 3,
  source_adresse: "12 rue des Tilleul, 99001 Valbrune",
  cible_adresse: "12 rue des Tilleuls, 99001",
  acteur: "admin",
  fusionne_le: "2026-12-06T10:15:00",
  annulee_le: null,
  annulee_par: null,
};
const FUSION_ANNULEE: FusionHistorique = {
  ...FUSION,
  id: 4,
  source_id: 12,
  cible_id: 11,
  source_adresse: null,
  cible_adresse: "3 allée des Saules, 99002 Fictiville",
  fusionne_le: "2026-12-05T09:00:00",
  annulee_le: "2026-12-05T09:30:00",
  annulee_par: "admin",
};

const ALIAS: ListeAlias = {
  alias: [
    {
      id: 5,
      champ: "bien.ville",
      variante: "VALBRUNE",
      canonique: "Valbrune",
      cree_par: "relecteur",
      cree_le: "2026-12-05T10:00:00",
      nb_utilisations: 4,
    },
  ],
};

const REFERENCES: ListeReferences = {
  registres: [
    {
      domaine: "factures",
      code: "fournisseur",
      titre: "Fournisseurs",
      fichier: "fournisseurs.csv",
      colonnes: ["identifiant", "raison_sociale", "ville"],
      cle: "identifiant",
      etat: "appris",
      nb_chargees: 0,
      nb_apprises: 1,
      apprises: [
        {
          id: 3,
          valeurs: {
            identifiant: "123456789",
            raison_sociale: "Papeterie Fictive",
            ville: "Valbrune",
          },
          provenance: "apprise",
          appris_le: "2026-12-20T10:00:00",
          appris_par: "relecteur",
          appris_rapport_id: 42,
        },
      ],
    },
    {
      domaine: "immobilier",
      code: "bien",
      titre: "Biens",
      fichier: "biens.csv",
      colonnes: ["ref_bien", "adresse"],
      cle: "ref_bien",
      etat: "officiel",
      nb_chargees: 40,
      nb_apprises: 0,
      apprises: [],
    },
  ],
};

const COMPTES: ListeUtilisateurs = {
  roles: ["lecteur", "relecteur", "admin"],
  utilisateurs: [
    {
      login: "admin",
      nom: "Admin démo",
      role: "admin",
      actif: true,
      mdp_a_changer: false,
    },
    {
      login: "lecteur",
      nom: "Lecteur démo",
      role: "lecteur",
      actif: true,
      mdp_a_changer: true,
    },
  ],
};

const PARAMETRES: Parametres = {
  seuil_qualite: 80,
  fournisseur_ia: "mock",
  modele_ia: "mock",
  max_retry_structure: 2,
  max_retry_donnees: 1,
  watchdog_s: 600,
  debit_extractions_minute: null,
  alerte_worker_delai_minutes: 5,
};

const DOUBLONS_DIAG: DoublonsDiagnostiqueurs = {
  nb_groupes: 1,
  groupes: [
    {
      cle: "cabinet fictif|organisme test",
      cible_suggeree_id: 4,
      membres: [
        {
          id: 4,
          raison_sociale: "Cabinet Fictif",
          numero_certification: "F-1",
          organisme_certificateur: "Organisme Test",
          nb_diagnostics: 5,
        },
        {
          id: 9,
          raison_sociale: "CABINET FICTIF",
          numero_certification: "F-1-B",
          organisme_certificateur: "Organisme Test",
          nb_diagnostics: 1,
        },
      ],
    },
  ],
};

const APERCU_DIAG: ApercuDiagnostiqueurs = {
  source: DOUBLONS_DIAG.groupes[0]!.membres[1]!,
  cible: DOUBLONS_DIAG.groupes[0]!.membres[0]!,
  doublon_probable: true,
  diagnostics_deplaces: 1,
  diagnostics_fusionnes: 0,
  champs_completes: ["nom_operateur"],
  avertissements: ["Le numéro de certification F-1-B disparaît."],
};

type Reponse = { status?: number; body: unknown };

/** A fake server; `sur` overrides the answer of one "METHOD path". */
function serveur(moi: unknown = ADMIN, sur: Record<string, Reponse> = {}) {
  let doublons = DOUBLONS;
  let doublonsDiag = DOUBLONS_DIAG;
  let fusions = [FUSION, FUSION_ANNULEE];
  return mockFetch((url, init) => {
    const cle = `${init?.method ?? "GET"} ${url.pathname}`;
    if (sur[cle]) return sur[cle];
    switch (cle) {
      case "GET /api/moi":
        return { body: moi };
      case "GET /api/admin/doublons":
        return { body: doublons };
      case "GET /api/admin/biens/fusion-apercu":
        return { body: APERCU };
      case "POST /api/admin/biens/fusionner":
        doublons = {
          ...DOUBLONS,
          nb_biens: 39,
          nb_groupes: 0,
          nb_biens_concernes: 0,
          groupes: [],
        };
        return {
          body: {
            deplaces: 1,
            fusionnes: 1,
            groupes_avant: 1,
            groupes_apres: 0,
            fusion_id: 7,
          },
        };
      case "GET /api/admin/diagnostiqueurs/doublons":
        return { body: doublonsDiag };
      case "GET /api/admin/diagnostiqueurs/fusion-apercu":
        return { body: APERCU_DIAG };
      case "POST /api/admin/diagnostiqueurs/fusionner":
        doublonsDiag = { nb_groupes: 0, groupes: [] };
        return { body: { deplaces: 1, fusionnes: 0, fusion_id: 8 } };
      case "GET /api/admin/fusions":
        return { body: { fusions } };
      case "POST /api/admin/fusions/7/annuler": {
        const annulee = {
          ...FUSION,
          annulee_le: "2026-12-06T11:00:00",
          annulee_par: "admin",
        };
        fusions = [annulee, FUSION_ANNULEE];
        return { body: annulee };
      }
      case "GET /api/admin/standardisation":
        return {
          body: {
            champs: [
              "bien.ville",
              "bien.reference_cadastrale",
              "diagnostiqueur.raison_sociale",
            ],
          },
        };
      case "POST /api/admin/standardiser": {
        const corps = JSON.parse(String(init?.body)) as {
          champ: string;
          appliquer: boolean;
          motif_confirmation: string | null;
        };
        // Like the server: two different parcels need a reason (issue #74 policy).
        if (
          corps.champ === "bien.reference_cadastrale" &&
          !corps.motif_confirmation
        ) {
          return {
            status: 409,
            body: {
              detail:
                "Cet alias relierait deux références cadastrales différentes.",
            },
          };
        }
        return {
          body: {
            champ: corps.champ,
            lignes_concernees: 3,
            applique: corps.appliquer,
          },
        };
      }
      case "GET /api/admin/alias":
        return { body: ALIAS };
      case "GET /api/admin/references":
        return { body: REFERENCES };
      case "DELETE /api/admin/references/fournisseur/3":
        return { body: { statut: "retirée" } };
      case "DELETE /api/admin/alias/5":
        return { body: { statut: "supprimé" } };
      case "GET /api/admin/utilisateurs":
        return { body: COMPTES };
      case "GET /api/admin/parametres":
        return { body: PARAMETRES };
      case "POST /api/admin/archiver":
        return { body: { archives: 2 } };
    }
    if (init?.method === "PUT" || init?.method === "POST") {
      return { body: { login: "x", ...JSON.parse(String(init.body)) } };
    }
    return { status: 404, body: { detail: "inconnu" } };
  });
}

/** Calls of the fake server, as "METHOD path?query" with their JSON body. */
function appels(fetchMock: ReturnType<typeof serveur>, methode: string) {
  return fetchMock.mock.calls
    .filter(([, init]) => (init?.method ?? "GET") === methode)
    .map(([input, init]) => {
      const url = new URL(String(input), "http://localhost");
      return {
        url: url.pathname + url.search,
        corps: init?.body ? JSON.parse(String(init.body)) : null,
      };
    });
}

describe("AdminPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("n'est montrée qu'aux administrateurs (le serveur vérifie de son côté)", async () => {
    const fetchMock = serveur(RELECTEUR);
    renderApp("/admin");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cette page est réservée aux administrateurs.",
    );
    expect(
      screen.queryByRole("link", { name: "Administration" }),
    ).not.toBeInTheDocument();
    const urls = fetchMock.mock.calls.map(([input]) => String(input));
    expect(urls.some((u) => u.includes("/api/admin/"))).toBe(false);
  });

  it("mesure les doublons, montre l'aperçu avant/après puis fusionne après confirmation", async () => {
    const confirmer = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const fetchMock = serveur();
    renderApp("/admin");

    expect(
      await screen.findByRole("link", { name: "Administration" }),
    ).toBeInTheDocument();
    const section = await screen.findByRole("region", {
      name: "Biens en double probable",
    });
    expect(
      await within(section).findByText(
        /concernant 2 bien\(s\) sur 40 \(mesure avant correction\)/,
      ),
    ).toBeInTheDocument();
    expect(
      within(section).getByLabelText("Conserver le bien n° 3"),
    ).toBeChecked();
    expect(
      within(section).getByLabelText("Supprimer le bien n° 8"),
    ).toBeChecked();

    fireEvent.click(
      within(section).getByRole("button", { name: "Voir l'aperçu" }),
    );
    const apercu = await within(section).findByLabelText("Aperçu de la fusion");
    expect(appels(fetchMock, "GET").map((a) => a.url)).toContain(
      "/api/admin/biens/fusion-apercu?source_id=8&cible_id=3",
    );
    const ville = within(apercu).getByRole("row", { name: /^Ville/ });
    // Kept property before, after (filled in), removed property.
    const cellules = within(ville).getAllByRole("cell");
    expect(cellules.map((c) => c.textContent)).toEqual([
      "—",
      "Valbrunecomplété",
      "Valbrune",
    ]);
    expect(
      within(apercu).getByRole("row", { name: /^Surface/ }),
    ).toHaveTextContent("64 m²");
    expect(
      within(apercu).getByRole("row", { name: /^Type de bien/ }),
    ).toHaveTextContent("Appartement");
    expect(apercu).toHaveTextContent(
      "DPE du 05/01/2024 (rapport n° 21) : fusionné, rapport n° 21 conservé",
    );
    expect(apercu).toHaveTextContent(
      "Amiante du 01/06/2023 (rapport n° 23) : déplacé",
    );

    // First answer "Cancel" to the browser's question: nothing is sent.
    fireEvent.click(
      within(apercu).getByRole("button", { name: "Confirmer la fusion" }),
    );
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(appels(fetchMock, "POST")).toEqual([]);

    fireEvent.click(
      within(apercu).getByRole("button", { name: "Confirmer la fusion" }),
    );
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "Fusion faite : 1 diagnostic(s) déplacé(s), 1 fusionné(s). Groupes de doublons : 1 → 0.",
    );
    expect(appels(fetchMock, "POST")).toEqual([
      {
        url: "/api/admin/biens/fusionner",
        corps: { source_id: 8, cible_id: 3 },
      },
    ]);
    expect(
      await within(section).findByText("Aucun doublon détecté."),
    ).toBeInTheDocument();
  });

  it("un autre choix efface l'aperçu ; deux fois le même bien est impossible", async () => {
    serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Biens en double probable",
    });
    fireEvent.click(
      await within(section).findByRole("button", { name: "Voir l'aperçu" }),
    );
    await within(section).findByLabelText("Aperçu de la fusion");

    fireEvent.click(within(section).getByLabelText("Supprimer le bien n° 3"));
    expect(
      within(section).queryByLabelText("Aperçu de la fusion"),
    ).not.toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Voir l'aperçu" }),
    ).toBeDisabled();
    expect(
      within(section).getByText("Choisissez deux biens différents."),
    ).toBeInTheDocument();
  });

  it("affiche le refus du serveur pour l'aperçu", async () => {
    serveur(ADMIN, {
      "GET /api/admin/biens/fusion-apercu": {
        status: 400,
        body: { detail: "bien introuvable" },
      },
    });
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Biens en double probable",
    });
    fireEvent.click(
      await within(section).findByRole("button", { name: "Voir l'aperçu" }),
    );
    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "bien introuvable",
    );
  });

  it("liste les fusions et en annule une après confirmation", async () => {
    const confirmer = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Historique des fusions",
    });
    const ligne = await within(section).findByRole("row", {
      name: /n° 8 · 12 rue des Tilleul,/,
    });
    expect(ligne).toHaveTextContent("n° 3 · 12 rue des Tilleuls, 99001");
    // Address unknown in the copy: the number alone. An undone merge has no button.
    const ancienne = within(section).getByRole("row", {
      name: /^05\/12\/2026/,
    });
    expect(ancienne).toHaveTextContent("n° 12");
    expect(ancienne).toHaveTextContent("Annulée le 05/12/2026 09:30 par admin");
    expect(within(ancienne).queryByRole("button")).not.toBeInTheDocument();

    // "Cancel" to the browser's question: nothing is sent.
    fireEvent.click(
      within(ligne).getByRole("button", { name: "Annuler la fusion" }),
    );
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(appels(fetchMock, "POST")).toEqual([]);

    fireEvent.click(
      within(ligne).getByRole("button", { name: "Annuler la fusion" }),
    );
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "Fusion annulée : le bien n° 8 est rétabli et le n° 3 a retrouvé son état d'avant la fusion.",
    );
    expect(appels(fetchMock, "POST")).toEqual([
      { url: "/api/admin/fusions/7/annuler", corps: null },
    ]);
    // Both lists are read again: the merge is marked undone, the duplicate shows again.
    await waitFor(() =>
      expect(
        within(section).queryByRole("button", { name: "Annuler la fusion" }),
      ).toBeNull(),
    );
    const urls = appels(fetchMock, "GET").map((a) => a.url);
    expect(urls.filter((u) => u === "/api/admin/fusions")).toHaveLength(2);
    expect(urls.filter((u) => u === "/api/admin/doublons")).toHaveLength(2);
  });

  it("affiche tel quel le refus du serveur pour une annulation", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    serveur(ADMIN, {
      "POST /api/admin/fusions/7/annuler": {
        status: 409,
        body: { detail: "les données ont été modifiées depuis la fusion" },
      },
    });
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Historique des fusions",
    });
    const ligne = await within(section).findByRole("row", {
      name: /n° 8 · 12 rue des Tilleul,/,
    });
    fireEvent.click(
      within(ligne).getByRole("button", { name: "Annuler la fusion" }),
    );
    expect(await within(ligne).findByRole("alert")).toHaveTextContent(
      "les données ont été modifiées depuis la fusion",
    );
    expect(
      within(ligne).getByRole("button", { name: "Annuler la fusion" }),
    ).toBeEnabled();
  });

  it("diagnostiqueurs : suggestion, aperçu, puis fusion confirmée", async () => {
    const confirmer = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Diagnostiqueurs en double probable",
    });
    // The server's suggestion (most diagnostics) is kept, the other one is removed.
    expect(
      await within(section).findByLabelText("Conserver le diagnostiqueur n° 4"),
    ).toBeChecked();
    expect(
      within(section).getByLabelText("Supprimer le diagnostiqueur n° 9"),
    ).toBeChecked();
    // Nothing is merged before the preview and the confirmation.
    expect(appels(fetchMock, "POST")).toEqual([]);

    fireEvent.click(
      within(section).getByRole("button", { name: "Voir l'aperçu" }),
    );
    const apercu = await within(section).findByLabelText("Aperçu de la fusion");
    expect(apercu).toHaveTextContent("1 diagnostic(s) déplacé(s)");
    expect(apercu).toHaveTextContent("Champs complétés : nom de l'opérateur");
    expect(apercu).toHaveTextContent("F-1-B disparaît");

    const confirmerBtn = within(apercu).getByRole("button", {
      name: "Confirmer la fusion",
    });
    fireEvent.click(confirmerBtn); // "Cancel" to the browser's question
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(appels(fetchMock, "POST")).toEqual([]);

    fireEvent.click(confirmerBtn);
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "Fusion faite : 1 diagnostic(s) déplacé(s), 0 fusionné(s).",
    );
    expect(appels(fetchMock, "POST")).toEqual([
      {
        url: "/api/admin/diagnostiqueurs/fusionner",
        corps: { source_id: 9, cible_id: 4, confirme: true },
      },
    ]);
    expect(
      await within(section).findByText("Aucun doublon détecté."),
    ).toBeVisible();
  });

  it("diagnostiqueurs : le refus du serveur est affiché tel quel", async () => {
    serveur(ADMIN, {
      "GET /api/admin/diagnostiqueurs/fusion-apercu": {
        status: 400,
        body: { detail: "diagnostiqueur introuvable" },
      },
    });
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Diagnostiqueurs en double probable",
    });
    fireEvent.click(
      await within(section).findByRole("button", { name: "Voir l'aperçu" }),
    );
    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "diagnostiqueur introuvable",
    );
  });

  it("standardise : aperçu du nombre de lignes, puis application confirmée", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Standardiser une valeur",
    });
    await within(section).findByRole("option", { name: "Diagnostiqueur" });

    fireEvent.change(within(section).getByLabelText("Champ"), {
      target: { value: "diagnostiqueur.raison_sociale" },
    });
    fireEvent.change(within(section).getByLabelText("Écriture à remplacer"), {
      target: { value: " Diag Fictif " },
    });
    fireEvent.change(within(section).getByLabelText("Écriture retenue"), {
      target: { value: "Diagnostics Fictifs" },
    });
    fireEvent.click(
      within(section).getByRole("button", { name: "Prévisualiser" }),
    );
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "Aperçu : 3 ligne(s) seraient modifiées (« Diag Fictif » → « Diagnostics Fictifs »).",
    );

    fireEvent.click(
      within(section).getByRole("button", { name: "Appliquer à 3 ligne(s)" }),
    );
    expect(
      await within(section).findByText(/3 ligne\(s\) standardisée\(s\)/),
    ).toBeInTheDocument();
    expect(appels(fetchMock, "POST").map((a) => a.corps)).toEqual([
      {
        champ: "diagnostiqueur.raison_sociale",
        variante: "Diag Fictif",
        canonique: "Diagnostics Fictifs",
        appliquer: false,
        motif_confirmation: null,
      },
      {
        champ: "diagnostiqueur.raison_sociale",
        variante: "Diag Fictif",
        canonique: "Diagnostics Fictifs",
        appliquer: true,
        motif_confirmation: null,
      },
    ]);
  });

  it("supprime un alias après confirmation", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", { name: /Alias appris/ });
    const ligne = await within(section).findByRole("row", { name: /VALBRUNE/ });
    expect(ligne).toHaveTextContent("Ville");
    fireEvent.click(within(ligne).getByRole("button", { name: "Supprimer" }));
    await waitFor(() =>
      expect(appels(fetchMock, "DELETE").map((a) => a.url)).toEqual([
        "/api/admin/alias/5",
      ]),
    );
  });

  it("montre, corrige, retire et exporte les références apprises (#219)", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Références apprises",
    });
    const ligne = await within(section).findByRole("row", {
      name: /Papeterie Fictive/,
    });
    expect(ligne).toHaveTextContent("relecteur");
    expect(within(ligne).getByRole("link", { name: "rapport n° 42" })).toHaveAttribute(
      "href",
      "/rapports/42",
    );
    expect(within(section).getByText("référence chargée")).toBeInTheDocument();
    expect(within(section).getByText("apprise par la revue")).toBeInTheDocument();
    expect(
      within(section).getAllByRole("link", { name: "Exporter en CSV" })[0],
    ).toHaveAttribute("href", "/api/admin/references/fournisseur/export.csv");

    fireEvent.click(within(ligne).getByRole("button", { name: "Corriger" }));
    fireEvent.change(within(ligne).getByRole("textbox", { name: "ville" }), {
      target: { value: "Fictiville" },
    });
    fireEvent.click(within(ligne).getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(appels(fetchMock, "PUT")).toEqual([
        {
          url: "/api/admin/references/fournisseur/3",
          corps: {
            valeurs: {
              identifiant: "123456789",
              raison_sociale: "Papeterie Fictive",
              ville: "Fictiville",
            },
          },
        },
      ]),
    );

    const ligneApres = await within(section).findByRole("row", {
      name: /Papeterie Fictive/,
    });
    fireEvent.click(within(ligneApres).getByRole("button", { name: "Retirer" }));
    await waitFor(() =>
      expect(appels(fetchMock, "DELETE").map((a) => a.url)).toEqual([
        "/api/admin/references/fournisseur/3",
      ]),
    );
  });

  it("gère les comptes et affiche le refus du serveur (dernier administrateur)", async () => {
    const confirmer = vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur(ADMIN, {
      "PUT /api/admin/utilisateurs/admin/role": {
        status: 400,
        body: { detail: "Impossible : c'est le dernier administrateur actif." },
      },
    });
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Comptes et droits",
    });
    const lecteur = await within(section).findByRole("row", {
      name: /Lecteur démo/,
    });
    expect(lecteur).toHaveTextContent("mot de passe provisoire");

    fireEvent.change(within(lecteur).getByLabelText("Rôle de lecteur"), {
      target: { value: "relecteur" },
    });
    fireEvent.click(within(lecteur).getByRole("button", { name: "Changer" }));
    expect(await within(section).findByRole("status")).toHaveTextContent(
      "lecteur a maintenant le rôle Relecteur.",
    );

    fireEvent.click(
      within(lecteur).getByRole("button", { name: "Désactiver" }),
    );
    expect(confirmer).toHaveBeenCalledWith(
      "Désactiver le compte lecteur ? Il ne pourra plus se connecter.",
    );

    const admin = within(section).getByRole("row", { name: /Admin démo/ });
    fireEvent.change(within(admin).getByLabelText("Rôle de admin"), {
      target: { value: "lecteur" },
    });
    fireEvent.click(within(admin).getByRole("button", { name: "Changer" }));
    expect(await within(admin).findByRole("alert")).toHaveTextContent(
      "Impossible : c'est le dernier administrateur actif.",
    );

    fireEvent.click(within(section).getByText("Créer un compte"));
    fireEvent.change(within(section).getByLabelText("Identifiant"), {
      target: { value: "nouveau" },
    });
    fireEvent.change(within(section).getByLabelText("Nom"), {
      target: { value: "Compte fictif" },
    });
    fireEvent.change(
      within(section).getAllByLabelText("Rôle")[0] as HTMLElement,
      {
        target: { value: "relecteur" },
      },
    );
    fireEvent.change(
      within(section).getByLabelText("Mot de passe provisoire"),
      {
        target: { value: "provisoire-123" },
      },
    );
    fireEvent.click(
      within(section).getByRole("button", { name: "Créer le compte" }),
    );

    await waitFor(() =>
      expect(appels(fetchMock, "PUT").map((a) => [a.url, a.corps])).toEqual([
        ["/api/admin/utilisateurs/lecteur/role", { role: "relecteur" }],
        ["/api/admin/utilisateurs/lecteur/actif", { actif: false }],
        ["/api/admin/utilisateurs/admin/role", { role: "lecteur" }],
      ]),
    );
    await waitFor(() =>
      expect(appels(fetchMock, "POST")).toContainEqual({
        url: "/api/admin/utilisateurs",
        corps: {
          login: "nouveau",
          nom: "Compte fictif",
          role: "relecteur",
          mot_de_passe: "provisoire-123",
        },
      }),
    );
  });

  it("enregistre le seuil et archive après confirmation ; lien de sauvegarde", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur(ADMIN, {
      "PUT /api/admin/parametres": { body: { seuil_qualite: 75 } },
    });
    renderApp("/admin");
    const reglages = await screen.findByRole("region", { name: "Réglages" });
    const seuil = await within(reglages).findByLabelText(
      /Seuil de validation automatique/,
    );
    expect(seuil).toHaveValue(80);
    expect(
      within(reglages).getByRole("button", { name: "Enregistrer le seuil" }),
    ).toBeDisabled();
    fireEvent.change(seuil, { target: { value: "75" } });
    fireEvent.click(
      within(reglages).getByRole("button", { name: "Enregistrer le seuil" }),
    );
    expect(await within(reglages).findByRole("status")).toHaveTextContent(
      "Seuil qualité : 80 → 75.",
    );
    expect(appels(fetchMock, "PUT")).toEqual([
      { url: "/api/admin/parametres", corps: { seuil_qualite: 75 } },
    ]);

    const maintenance = screen.getByRole("region", { name: "Maintenance" });
    fireEvent.click(
      within(maintenance).getByRole("button", {
        name: "Archiver les rapports versés",
      }),
    );
    expect(await within(maintenance).findByRole("status")).toHaveTextContent(
      "2 rapport(s) archivé(s).",
    );
    expect(
      within(maintenance).getByRole("link", {
        name: "Télécharger une sauvegarde JSON",
      }),
    ).toHaveAttribute("href", "/api/admin/sauvegarde");
  });
  it("standardise une référence cadastrale : le serveur exige un motif, renvoyé ensuite", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur();
    renderApp("/admin");
    const section = await screen.findByRole("region", {
      name: "Standardiser une valeur",
    });
    await within(section).findByRole("option", {
      name: "Référence cadastrale",
    });
    fireEvent.change(within(section).getByLabelText("Champ"), {
      target: { value: "bien.reference_cadastrale" },
    });
    fireEvent.change(within(section).getByLabelText("Écriture à remplacer"), {
      target: { value: "MH 0019" },
    });
    fireEvent.change(within(section).getByLabelText("Écriture retenue"), {
      target: { value: "SV 0306" },
    });
    expect(within(section).queryByLabelText(/Motif/)).not.toBeInTheDocument();
    fireEvent.click(
      within(section).getByRole("button", { name: "Prévisualiser" }),
    );
    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "deux références cadastrales différentes",
    );

    fireEvent.change(within(section).getByLabelText(/Motif/), {
      target: { value: "parcelle renumérotée" },
    });
    fireEvent.click(
      within(section).getByRole("button", { name: "Prévisualiser" }),
    );
    fireEvent.click(
      await within(section).findByRole("button", {
        name: "Appliquer à 3 ligne(s)",
      }),
    );
    expect(
      await within(section).findByText(/3 ligne\(s\) standardisée\(s\)/),
    ).toBeInTheDocument();
    expect(
      appels(fetchMock, "POST").map((a) => a.corps.motif_confirmation),
    ).toEqual([null, "parcelle renumérotée", "parcelle renumérotée"]);
  });

  it("règle le plafond d'extractions et le délai d'alerte dans Réglages", async () => {
    const fetchMock = serveur(ADMIN, {
      "PUT /api/admin/debit": { body: { debit_extractions_minute: 30 } },
      "PUT /api/admin/alerte-worker": {
        status: 400,
        body: { detail: "Le délai doit être compris entre 1 et 1440 minutes." },
      },
    });
    renderApp("/admin");
    const reglages = await screen.findByRole("region", { name: "Réglages" });

    const plafond = await within(reglages).findByLabelText(
      /Extractions lancées par minute/,
    );
    expect(plafond).toHaveValue(0);
    const boutonPlafond = within(reglages).getByRole("button", {
      name: "Enregistrer le plafond",
    });
    expect(boutonPlafond).toBeDisabled();
    fireEvent.change(plafond, { target: { value: "30" } });
    fireEvent.click(boutonPlafond);
    expect(
      await within(reglages).findByText(
        "Plafond enregistré : 30 extraction(s) par minute au plus.",
      ),
    ).toBeInTheDocument();

    const delai = within(reglages).getByLabelText(
      /Alerte « worker silencieux » après/,
    );
    expect(delai).toHaveValue(5);
    fireEvent.change(delai, { target: { value: "2000" } });
    fireEvent.submit(delai.closest("form")!);
    expect(await within(reglages).findByRole("alert")).toHaveTextContent(
      "Le délai doit être compris entre 1 et 1440 minutes.",
    );
    expect(appels(fetchMock, "PUT")).toEqual([
      { url: "/api/admin/debit", corps: { debit_extractions_minute: 30 } },
      {
        url: "/api/admin/alerte-worker",
        corps: { alerte_worker_delai_minutes: 2000 },
      },
    ]);
  });
});
