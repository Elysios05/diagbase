import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ResultatRevue } from "../api/client";
import { RELECTEUR, SCORE, TRIAGE, ecran, entree } from "../fixtures";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const RESULTAT: ResultatRevue = {
  rapport_id: 1,
  statut: "PARSED",
  decisions: 1,
  alias_crees: [
    "diagnostiqueur.raison_sociale : « Diag. Hirondelle » → « Diagnostics Hirondelle »",
  ],
  autres_corriges: 3,
  autres_sortis_de_revue: 2,
  propagation_ok: true,
  message:
    "Décision enregistrée. 3 autre(s) rapport(s) corrigé(s) grâce à votre décision, dont 2 sorti(s) de la file de revue.",
};

type Options = {
  verrou?: { status: number; body: unknown }; // answer to POST .../verrou
  resultat?: ResultatRevue; // answer to the decision
  verrouPar?: string; // who holds the lock, as the screen data says
};

/** Fake server for the review screen of report 1. */
function serveur(options: Options) {
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return (
        options.verrou ?? { status: 200, body: { verrou_par: "relecteur" } }
      );
    }
    if (url.pathname === "/api/revue/1/decisions")
      return { body: options.resultat ?? RESULTAT };
    if (url.pathname === "/api/revue/suivant")
      return { body: { rapport_id: 2 } };
    if (url.pathname === "/api/revue/2") return { body: ecran(2) };
    return { body: ecran(1, { verrou_par: options.verrouPar ?? null }) };
  });
}

describe("RevueFilePage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("garde l'ordre du serveur et montre l'impact", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/revue/triage") return { body: TRIAGE };
      return {
        body: {
          regle:
            "Les rapports dont la cause touche le plus de rapports d'abord.",
          rapports: [entree(7, 1, 3), entree(2, 2, 1)],
        },
      };
    });

    renderApp("/revue");

    const lignes = await screen.findAllByRole("row");
    expect(
      within(lignes[1] as HTMLElement).getByText("rapport_0007.pdf"),
    ).toBeInTheDocument();
    expect(
      within(lignes[1] as HTMLElement).getByText("3 rapports"),
    ).toBeInTheDocument();
    expect(
      within(lignes[2] as HTMLElement).getByText("rapport_0002.pdf"),
    ).toBeInTheDocument();
    expect(screen.getByText(/touche le plus de rapports/)).toBeInTheDocument();
  });

  it("répète le refus du serveur à un lecteur", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { status: 403, body: { detail: "Rôle « relecteur » requis." } },
    );

    renderApp("/revue");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Rôle « relecteur » requis.",
    );
  });
});

describe("RevuePage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("prend le verrou, montre le désaccord et envoie la décision", async () => {
    const fetchMock = serveur({});

    renderApp("/revue/1");

    const bloc = await screen.findByRole("group", { name: "Diagnostiqueur" });
    expect(within(bloc).getByText("Diag. Hirondelle")).toBeInTheDocument();
    expect(
      within(bloc).getByText("Diagnostics Hirondelle"),
    ).toBeInTheDocument();
    expect(
      within(bloc).getByText("Société : Diag. Hirondelle"),
    ).toBeInTheDocument();
    expect(within(bloc).getAllByRole("radio")).toHaveLength(4);

    const enregistrer = screen.getByRole("button", {
      name: "Enregistrer la décision",
    });
    expect(enregistrer).toBeDisabled(); // no decision chosen yet
    const choix = within(bloc).getByRole("radio", {
      name: /Garder la référence et mémoriser/,
    });
    await waitFor(() => expect(choix).toBeEnabled()); // enabled once the lock is ours
    fireEvent.click(choix);
    fireEvent.click(enregistrer);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "3 autre(s) rapport(s) corrigé(s) grâce à votre décision",
    );
    expect(
      screen.getByText(
        "Variante(s) mémorisée(s) : diagnostiqueur « Diag. Hirondelle » → « Diagnostics Hirondelle »",
      ),
    ).toBeInTheDocument();
    const envoi = fetchMock.mock.calls.find(([u]) =>
      String(u).endsWith("/decisions"),
    );
    expect(JSON.parse(String(envoi?.[1]?.body))).toEqual({
      decisions: [
        {
          champ: "diagnostiqueur.raison_sociale",
          choix: "reference_alias",
          valeur_ia: "Diag. Hirondelle",
          valeur_reference: "Diagnostics Hirondelle",
        },
      ],
    });

    // Next report: asks the server which one, after this one.
    fireEvent.click(screen.getByRole("button", { name: "Rapport suivant" }));
    expect(
      await screen.findByRole("heading", { name: /rapport_0002\.pdf/ }),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([u]) =>
        String(u).includes("/api/revue/suivant?apres=1"),
      ),
    ).toBe(true);
  });

  it("n'offre que les 2 décisions sans variante quand l'alias est impossible", async () => {
    mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (init?.method === "POST") return { body: { verrou_par: "relecteur" } };
      const base = ecran(1);
      const [d] = base.desaccords;
      return {
        body: { ...base, desaccords: [{ ...d, alias_possible: false }] },
      };
    });

    renderApp("/revue/1");

    const bloc = await screen.findByRole("group", { name: "Diagnostiqueur" });
    expect(within(bloc).getAllByRole("radio")).toHaveLength(2);
  });

  it("avertit si la correction des autres rapports a échoué", async () => {
    serveur({
      resultat: {
        ...RESULTAT,
        autres_corriges: 0,
        propagation_ok: false,
        message:
          "Votre décision est enregistrée. La correction des autres rapports a échoué (délai).",
      },
    });

    renderApp("/revue/1");

    const choix = await screen.findByRole("radio", {
      name: /Garder le document, ici seulement/,
    });
    await waitFor(() => expect(choix).toBeEnabled());
    fireEvent.click(choix);
    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer la décision" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "La correction des autres rapports a échoué",
    );
  });

  it("respecte le verrou d'un collègue et permet de le reprendre", async () => {
    const fetchMock = serveur({
      verrou: {
        status: 409,
        body: { detail: "le rapport n° 1 est en cours de revue par nora" },
      },
      verrouPar: "nora",
    });

    renderApp("/revue/1");

    expect(
      await screen.findByText(/en cours de revue par nora/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("radio", { name: /Garder la référence et mémoriser/ }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Enregistrer la décision" }),
    ).toBeDisabled();

    fireEvent.click(
      screen.getByRole("button", { name: "reprendre le verrou" }),
    );
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u]) =>
          String(u).endsWith("/api/revue/1/verrou?reprendre=true"),
        ),
      ).toBe(true),
    );
  });
});
