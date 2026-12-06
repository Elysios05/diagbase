// Secondary review actions: correct by hand, force, re-extract, reject, decide per cause.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RapportResume, ResultatRevue } from "../api/client";
import { RELECTEUR, SCORE, TRIAGE, ecran, entree, resume } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const FORCE: ResultatRevue = {
  rapport_id: 1,
  statut: "PARSED",
  decisions: 1,
  alias_crees: [],
  autres_corriges: 0,
  autres_sortis_de_revue: 0,
  propagation_ok: true,
  message: "Validation forcée enregistrée (motif journalisé).",
};

type Reponse = { status?: number; body: unknown };

/** Fake server for the review screen of report 1; `actions` answers POST .../<action>. */
function serveur(actions: Record<string, Reponse> = {}, verrou?: Reponse) {
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return verrou ?? { body: { verrou_par: "relecteur" } };
    }
    const action = url.pathname.split("/").pop() ?? "";
    if (method === "POST" && action in actions)
      return actions[action] as Reponse;
    return { body: ecran(1) };
  });
}

function rejete(): RapportResume {
  return { ...resume(1), statut: "REJECTED" };
}

/** Waits for the lock (the buttons are enabled once it is ours). */
async function attendreVerrou() {
  const relancer = await screen.findByRole("button", {
    name: "Relancer l'extraction",
  });
  await waitFor(() => expect(relancer).toBeEnabled());
}

function envoi(fetchMock: ReturnType<typeof mockFetch>, fin: string): unknown {
  const appel = fetchMock.mock.calls.find(([u]) => String(u).endsWith(fin));
  return appel ? JSON.parse(String(appel[1]?.body)) : undefined;
}

describe("Actions secondaires de la revue", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("envoie un champ corrigé à la main avec la décision", async () => {
    const fetchMock = serveur({
      decisions: {
        body: { ...FORCE, decisions: 2, message: "Décision enregistrée." },
      },
    });
    renderApp("/revue/1");
    await attendreVerrou();

    // Only the fields the server marks "modifiable" get a box.
    expect(
      screen.queryByRole("textbox", { name: /Corriger Type/ }),
    ).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Corriger Ville" }), {
      target: { value: " Valbrune-sur-Mer " },
    });
    fireEvent.click(
      screen.getByRole("radio", { name: /Garder le document, ici seulement/ }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer la décision" }),
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Décision enregistrée.",
    );
    expect(envoi(fetchMock, "/decisions")).toEqual({
      decisions: [
        {
          champ: "diagnostiqueur.raison_sociale",
          choix: "ia",
          valeur_ia: "Diag. Hirondelle",
          valeur_reference: "Diagnostics Hirondelle",
        },
        {
          champ: "bien.ville",
          choix: "manuel",
          valeur_saisie: "Valbrune-sur-Mer",
        },
      ],
    });
  });

  it("demande confirmation avant de forcer, puis reste sur le rapport", async () => {
    const confirmer = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const fetchMock = serveur({ forcer: { body: FORCE } });
    renderApp("/revue/1");
    await attendreVerrou();

    fireEvent.click(screen.getByText("Forcer la validation"));
    fireEvent.change(
      screen.getByRole("textbox", { name: /Motif \(obligatoire/ }),
      {
        target: { value: "nom vérifié sur le certificat" },
      },
    );
    const valider = screen.getByRole("button", {
      name: "Valider malgré le score",
    });
    fireEvent.click(valider);
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(envoi(fetchMock, "/forcer")).toBeUndefined(); // cancelled: nothing sent

    fireEvent.click(valider);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Validation forcée enregistrée",
    );
    expect(envoi(fetchMock, "/forcer")).toEqual({
      motif: "nom vérifié sur le certificat",
    });
    expect(
      screen.getByRole("button", { name: "Rapport suivant" }),
    ).toBeInTheDocument();
  });

  it("rejette après confirmation et affiche le refus du serveur", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    serveur({
      rejeter: {
        status: 409,
        body: { detail: "rapport en cours de revue par nora" },
      },
    });
    renderApp("/revue/1");
    await attendreVerrou();

    fireEvent.click(screen.getByText("Rejeter le rapport"));
    fireEvent.change(screen.getByRole("textbox", { name: "Motif du rejet" }), {
      target: { value: "doublon" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Rejeter ce rapport" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "rapport en cours de revue par nora",
    );
  });

  it("annonce le rejet", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveur({ rejeter: { body: rejete() } });
    renderApp("/revue/1");
    await attendreVerrou();

    fireEvent.click(screen.getByText("Rejeter le rapport"));
    fireEvent.change(screen.getByRole("textbox", { name: "Motif du rejet" }), {
      target: { value: "doublon" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Rejeter ce rapport" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Rapport n° 1 rejeté.",
    );
    expect(envoi(fetchMock, "/rejeter")).toEqual({ motif: "doublon" });
  });

  it("relance l'extraction après confirmation", async () => {
    const confirmer = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const fetchMock = serveur({
      relancer: { body: { ...resume(1), statut: "DISCOVERED" } },
    });
    renderApp("/revue/1");
    await attendreVerrou();

    // First answer "Annuler": nothing is sent.
    fireEvent.click(
      screen.getByRole("button", { name: "Relancer l'extraction" }),
    );
    expect(confirmer).toHaveBeenCalledWith(
      "Relancer l'extraction du rapport n° 1 ? L'extraction actuelle sera abandonnée.",
    );
    expect(envoi(fetchMock, "/relancer")).toBeUndefined();

    fireEvent.click(
      screen.getByRole("button", { name: "Relancer l'extraction" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Rapport n° 1 relancé en extraction.",
    );
  });

  it("grise toutes les actions sans le verrou et ne renvoie plus vers l'ancien écran", async () => {
    serveur(
      {},
      {
        status: 409,
        body: { detail: "le rapport n° 1 est en cours de revue par nora" },
      },
    );
    renderApp("/revue/1");

    expect(
      await screen.findByText(/en cours de revue par nora/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Relancer l'extraction" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Rejeter ce rapport" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Valider malgré le score" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("textbox", { name: "Corriger Ville" }),
    ).toBeDisabled();
    expect(screen.queryByText(/ancien écran/)).not.toBeInTheDocument();
  });
});

describe("Décision pour toute une cause", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  function serveurFile() {
    return mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/revue/triage") return { body: TRIAGE };
      if (url.pathname === "/api/revue/lot" && init?.method === "POST") {
        return {
          body: {
            traites: 1,
            verrouilles_ignores: 1,
            corriges_par_propagation: 0,
            message:
              "1 rapport(s) traité(s) par lot, 1 en cours de revue par un collègue ignoré(s).",
          },
        };
      }
      return {
        body: {
          regle: "Impact puis ancienneté.",
          rapports: [entree(7, 1, 2), entree(2, 2, 2)],
        },
      };
    });
  }

  it("montre les causes et applique une décision après confirmation", async () => {
    const confirmer = vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = serveurFile();
    renderApp("/revue");

    const titre = await screen.findByRole("heading", {
      name: "Causes les plus fréquentes",
    });
    const panneau = titre.closest("section") as HTMLElement;
    expect(within(panneau).getByText("(1 ouvert)")).toBeInTheDocument();
    expect(
      within(panneau).getByText(
        /1 rapport\(s\) ont une extraction inexploitable/,
      ),
    ).toBeInTheDocument();
    const select = within(panneau).getByRole("combobox", {
      name: "Décision pour Diagnostiqueur",
    });
    expect(within(select).getAllByRole("option")).toHaveLength(4);

    fireEvent.change(select, { target: { value: "reference" } });
    fireEvent.click(
      within(panneau).getByRole("button", { name: "Appliquer à 2" }),
    );

    expect(confirmer).toHaveBeenCalledWith(
      "Appliquer cette décision aux 2 rapport(s) de la cause « Diagnostiqueur » ?",
    );
    expect(await within(panneau).findByRole("status")).toHaveTextContent(
      "1 rapport(s) traité(s) par lot",
    );
    expect(envoi(fetchMock, "/api/revue/lot")).toEqual({
      champ: "diagnostiqueur.raison_sociale",
      valeur_ia: "Diag. Hirondelle",
      valeur_reference: "Diagnostics Hirondelle",
      choix: "reference",
    });
  });

  it("n'envoie rien si on annule", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const fetchMock = serveurFile();
    renderApp("/revue");

    fireEvent.click(
      await screen.findByRole("button", { name: "Appliquer à 2" }),
    );

    expect(envoi(fetchMock, "/api/revue/lot")).toBeUndefined();
  });
});

describe("Verdicts illisibles dans le triage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("les liste par champ, avec un lien par rapport et sans décision groupée", async () => {
    const triage = {
      ...TRIAGE,
      groupes: [],
      verdicts_illisibles: [
        {
          champ: "resultat.classe_ges",
          motif:
            "verdict illisible sur le scan : classe d'émissions de gaz à effet de serre",
          rapports: [12, 15],
          nb: 2,
        },
      ],
    };
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/revue/triage") return { body: triage };
      return {
        body: {
          regle: "Impact puis ancienneté.",
          rapports: [entree(12, 1, 1)],
        },
      };
    });
    renderApp("/revue");

    const titre = await screen.findByRole("heading", {
      name: "Résultat illisible sur le scan, à lire sur le document",
    });
    const bloc = titre.parentElement as HTMLElement;
    const ligne = within(bloc).getByRole("row", { name: /Classe GES/ });
    expect(within(ligne).getByRole("link", { name: "n° 12" })).toHaveAttribute(
      "href",
      "/revue/12",
    );
    expect(within(ligne).getByRole("link", { name: "n° 15" })).toHaveAttribute(
      "href",
      "/revue/15",
    );
    expect(within(bloc).queryByRole("combobox")).not.toBeInTheDocument();
    expect(within(bloc).queryByRole("button")).not.toBeInTheDocument();
  });
});
