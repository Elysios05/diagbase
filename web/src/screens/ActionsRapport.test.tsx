// Actions on one report: restart from ERROR (#87), reclassify (#66), confirm a cadastral
// alias with a reason (#82). The buttons follow the role; the server checks it again.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RapportDetail, TypeDiagnosticOption } from "../api/client";
import { RELECTEUR, SCORE, detail, ecran, resume } from "../fixtures";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const ADMIN = {
  ...RELECTEUR,
  login: "admin",
  nom: "Admin démo",
  role: "admin",
};

const TYPES: TypeDiagnosticOption[] = [
  { code: "DPE", libelle: "Diagnostic de performance énergétique" },
  { code: "AMIANTE", libelle: "Repérage amiante" },
  { code: "PLOMB", libelle: "Constat de risque d'exposition au plomb (CREP)" },
];

type Reponse = { status?: number; body: unknown };

function enErreur(): RapportDetail {
  return { ...detail(1), statut: "ERROR", message: "versement impossible" };
}

/** Fake server for the detail screen of report 1; `actions` answers POST .../<action>. */
function serveur(
  moi: unknown,
  rapport: RapportDetail,
  actions: Record<string, Reponse> = {},
) {
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: moi };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/rapports/types-diagnostic")
      return { body: TYPES };
    const action = url.pathname.split("/").pop() ?? "";
    if (method === "POST" && action in actions)
      return actions[action] as Reponse;
    return { body: rapport };
  });
}

function envoi(fetchMock: ReturnType<typeof mockFetch>, fin: string): unknown {
  const appel = fetchMock.mock.calls.find(([u]) => String(u).endsWith(fin));
  return appel ? JSON.parse(String(appel[1]?.body)) : undefined;
}

describe("Actions sur un rapport (détail)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("relance un rapport en erreur avec le motif (administrateur)", async () => {
    const confirmer = vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur(ADMIN, enErreur(), {
      "relance-erreur": { body: resume(1, { statut: "DISCOVERED" }) },
    });
    renderApp("/rapports/1");

    fireEvent.click(await screen.findByText("Relancer le rapport en erreur"));
    fireEvent.change(screen.getByLabelText(/Motif de la relance/), {
      target: { value: " PDF remplacé " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Rapport n° 1 relancé : il repart au début de la chaîne de traitement.",
    );
    expect(confirmer).toHaveBeenCalledOnce();
    expect(envoi(fetchMock, "/api/rapports/1/relance-erreur")).toEqual({
      motif: "PDF remplacé",
    });
  });

  it("montre le refus du serveur tel quel", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    serveur(ADMIN, enErreur(), {
      "relance-erreur": {
        status: 400,
        body: {
          detail:
            "seul un rapport « ERROR » peut être relancé (celui-ci est « COMMITTED »)",
        },
      },
    });
    renderApp("/rapports/1");

    fireEvent.click(await screen.findByText("Relancer le rapport en erreur"));
    fireEvent.change(screen.getByLabelText(/Motif de la relance/), {
      target: { value: "essai" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

    expect(
      await screen.findByText(
        "seul un rapport « ERROR » peut être relancé (celui-ci est « COMMITTED »)",
      ),
    ).toBeInTheDocument();
  });

  it("n'envoie rien si la confirmation est refusée", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const fetchMock = serveur(ADMIN, enErreur());
    renderApp("/rapports/1");

    fireEvent.click(await screen.findByText("Relancer le rapport en erreur"));
    fireEvent.change(screen.getByLabelText(/Motif de la relance/), {
      target: { value: "essai" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

    expect(envoi(fetchMock, "/relance-erreur")).toBeUndefined();
  });

  it("ne propose la relance qu'aux administrateurs, le reclassement aux relecteurs", async () => {
    serveur(RELECTEUR, enErreur());
    renderApp("/rapports/1");

    expect(
      await screen.findByText("Reclasser (mauvais type de diagnostic)"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Relancer le rapport en erreur"),
    ).not.toBeInTheDocument();
  });

  it("ne propose rien à un lecteur ni sur un rapport versé", async () => {
    serveur(ANONYME, enErreur());
    const { unmount } = renderApp("/rapports/1");
    expect(
      await screen.findByRole("heading", { name: "rapport_0001.pdf" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Actions sur le rapport" }),
    ).not.toBeInTheDocument();
    unmount();

    serveur(ADMIN, { ...detail(1), statut: "COMMITTED" });
    renderApp("/rapports/1");
    expect(
      await screen.findByRole("heading", { name: "rapport_0001.pdf" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Actions sur le rapport" }),
    ).not.toBeInTheDocument();
  });

  it("reclasse avec la liste du référentiel, sans le type actuel", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur(RELECTEUR, detail(1), {
      reclasser: { body: resume(1, { statut: "DISCOVERED", type: null }) },
    });
    renderApp("/rapports/1");

    fireEvent.click(
      await screen.findByText("Reclasser (mauvais type de diagnostic)"),
    );
    const liste = screen.getByLabelText("Nouveau type");
    await within(liste).findByRole("option", { name: "Repérage amiante" });
    expect(
      within(liste).queryByRole("option", { name: /performance énergétique/ }),
    ).toBeNull();
    const bouton = screen.getByRole("button", { name: "Reclasser" });
    expect(bouton).toBeDisabled(); // no type chosen yet

    fireEvent.change(liste, { target: { value: "AMIANTE" } });
    fireEvent.change(screen.getByLabelText(/Motif \(facultatif/), {
      target: { value: "page de garde amiante" },
    });
    fireEvent.click(bouton);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Rapport n° 1 reclassé en « Amiante » : il repart en extraction.",
    );
    expect(envoi(fetchMock, "/api/rapports/1/reclasser")).toEqual({
      type_diagnostic: "AMIANTE",
      motif: "page de garde amiante",
    });
  });

  it("écrit en clair la relance et le reclassement dans le journal", async () => {
    const r = detail(1);
    r.journal.push(
      {
        horodatage: "2026-12-06T09:00:00",
        evenement: "relance_manuelle",
        transition: "ERROR → DISCOVERED",
        etat_avant: "ERROR",
        etat_apres: "DISCOVERED",
        acteur: "admin",
        detail: JSON.stringify({
          motif: "PDF remplacé",
          erreur_precedente: "versement impossible",
        }),
      },
      {
        horodatage: "2026-12-06T09:10:00",
        evenement: "reclassement",
        transition: "REVIEW_REQUIRED → DISCOVERED",
        etat_avant: "REVIEW_REQUIRED",
        etat_apres: "DISCOVERED",
        acteur: "relecteur",
        detail: JSON.stringify({
          ancien_type: "DPE",
          nouveau_type: "AMIANTE",
          motif: null,
        }),
      },
    );
    serveur(ANONYME, r);
    renderApp("/rapports/1");

    expect(
      await screen.findByText("Relance manuelle : Erreur → Déposé"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "motif : PDF remplacé ; erreur précédente : versement impossible",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Reclassement : À revoir → Déposé"),
    ).toBeInTheDocument();
    expect(screen.getByText("DPE → Amiante ; sans motif")).toBeInTheDocument();
  });
});

// --- Review screen -------------------------------------------------------------------

const CADASTRE = {
  champ: "bien.reference_cadastrale",
  valeur_ia: "MH 0019",
  valeur_reference: "SV 0306",
  critere: "concordance_reference",
  message: "Le document indique « MH 0019 », la référence « SV 0306 ».",
  reference: null,
  extrait: "Cadastre : MH 0019",
  alias_possible: true,
};

const REFUS_ALIAS = {
  status: 409,
  body: {
    detail:
      "Cet alias relierait deux références cadastrales différentes (MH 0019 et SV 0306) : ce ne sont pas deux écritures de la même parcelle. Si vous êtes certain, confirmez en indiquant le motif ; sinon corrigez la valeur à la main.",
    code: "alias_cadastre_a_confirmer",
  },
};

const DECIDE = {
  rapport_id: 1,
  statut: "PARSED",
  decisions: 1,
  alias_crees: ["bien.reference_cadastrale : « MH 0019 » → « SV 0306 »"],
  autres_corriges: 0,
  autres_sortis_de_revue: 0,
  propagation_ok: true,
  message: "Décision enregistrée.",
};

/** Fake review server: the decision answers `reponses` in turn. */
function serveurRevue(
  reponses: Reponse[],
  actions: Record<string, Reponse> = {},
) {
  let n = 0;
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/rapports/types-diagnostic")
      return { body: TYPES };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return { body: { verrou_par: "relecteur" } };
    }
    if (url.pathname === "/api/revue/1/decisions")
      return reponses[n++] as Reponse;
    const action = url.pathname.split("/").pop() ?? "";
    if (method === "POST" && action in actions)
      return actions[action] as Reponse;
    return { body: ecran(1, { desaccords: [CADASTRE] }) };
  });
}

function corpsDecisions(fetchMock: ReturnType<typeof mockFetch>): unknown[] {
  return fetchMock.mock.calls
    .filter(([u]) => String(u).endsWith("/decisions"))
    .map(([, init]) => JSON.parse(String(init?.body)));
}

async function choisirAlias() {
  const bloc = await screen.findByRole("group", {
    name: "Référence cadastrale",
  });
  const choix = within(bloc).getByRole("radio", {
    name: /Garder la référence et mémoriser/,
  });
  await waitFor(() => expect(choix).toBeEnabled());
  fireEvent.click(choix);
  fireEvent.click(
    screen.getByRole("button", { name: "Enregistrer la décision" }),
  );
}

describe("Revue : alias entre deux parcelles et reclassement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("demande un motif puis renvoie la décision avec confirmation_alias", async () => {
    const fetchMock = serveurRevue([REFUS_ALIAS, { body: DECIDE }]);
    renderApp("/revue/1");
    await choisirAlias();

    expect(
      await screen.findByText(/deux références cadastrales différentes/),
    ).toBeInTheDocument();
    const confirmer = screen.getByRole("button", {
      name: "Confirmer quand même",
    });
    expect(confirmer).toBeDisabled(); // the reason is mandatory
    fireEvent.change(
      screen.getByLabelText("Motif de la confirmation (journalisé)"),
      {
        target: { value: " parcelle renumérotée " },
      },
    );
    fireEvent.click(confirmer);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Décision enregistrée.",
    );
    const [premier, second] = corpsDecisions(fetchMock);
    const base = {
      champ: "bien.reference_cadastrale",
      choix: "reference_alias",
      valeur_ia: "MH 0019",
      valeur_reference: "SV 0306",
    };
    expect(premier).toEqual({ decisions: [base] });
    expect(second).toEqual({
      decisions: [{ ...base, confirmation_alias: "parcelle renumérotée" }],
    });
  });

  it("ne propose pas la confirmation pour un autre refus 409", async () => {
    serveurRevue([
      {
        status: 409,
        body: { detail: "prenez d'abord le verrou de revue sur ce rapport" },
      },
    ]);
    renderApp("/revue/1");
    await choisirAlias();

    expect(
      await screen.findByText(
        "prenez d'abord le verrou de revue sur ce rapport",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirmer quand même" }),
    ).not.toBeInTheDocument();
  });

  it("reclasse depuis l'écran de revue", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveurRevue([], {
      reclasser: { body: resume(1, { statut: "DISCOVERED", type: null }) },
    });
    renderApp("/revue/1");

    fireEvent.click(
      await screen.findByText("Reclasser (mauvais type de diagnostic)"),
    );
    const liste = screen.getByLabelText("Nouveau type");
    await within(liste).findByRole("option", { name: /plomb/ });
    fireEvent.change(liste, { target: { value: "PLOMB" } });
    const bouton = screen.getByRole("button", { name: "Reclasser" });
    await waitFor(() => expect(bouton).toBeEnabled()); // once the lock is ours
    fireEvent.click(bouton);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Rapport n° 1 reclassé en « Plomb » : il repart en extraction.",
    );
    expect(envoi(fetchMock, "/api/rapports/1/reclasser")).toEqual({
      type_diagnostic: "PLOMB",
      motif: null,
    });
  });
});
