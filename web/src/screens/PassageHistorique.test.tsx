// Issue #156: a report opened from the assistant on a passage (its page, its zones framed), the
// history of the values on the report page, and "Ouvrir dans Questions".
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ChangementValeur, PassageRapport } from "../api/client";
import { ANONYME } from "../test-utils";
import { RELECTEUR, SCORE, detail, ecran } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const PASSAGE: PassageRapport = {
  id: 45,
  rapport_id: 1,
  page: 2,
  texte: "Absence d'indices d'infestation de termites.",
  zones: [
    { page: 2, x0: 50, top: 100, x1: 300, bottom: 112, largeur_page: 595, hauteur_page: 842 },
    { page: 2, x0: 50, top: 114, x1: 200, bottom: 126, largeur_page: 595, hauteur_page: 842 },
  ],
};

const HISTORIQUE: ChangementValeur[] = [
  {
    id: 1,
    cree_le: "2026-12-10T09:30:00",
    champ: "bien.surface",
    champ_libelle: "Surface",
    ancienne_valeur: { valeur: 64, unite: "m²" },
    nouvelle_valeur: { valeur: 64.5, unite: "m²" },
    source: "revue",
    utilisateur: "relecteur",
    motif: "décision de revue : manuel",
  },
  {
    id: 2,
    cree_le: "2026-12-11T08:00:00",
    champ: "bien.ville",
    champ_libelle: "Ville",
    ancienne_valeur: "VALBRUNE",
    nouvelle_valeur: "Valbrune",
    source: "admin",
    utilisateur: null,
    motif: null,
  },
];

type Options = { passage?: { status?: number; body: unknown }; historique?: unknown };

function serveur({ passage = { body: PASSAGE }, historique = [] }: Options = {}) {
  return mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: ANONYME };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/rapports/1/passages/45") return passage;
    if (url.pathname === "/api/rapports/1/historique") return { body: historique };
    return { body: detail(1) };
  });
}

describe("rapport ouvert sur un passage cité", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche la page du passage, l'encadre et cite son texte", async () => {
    serveur();
    renderApp("/rapports/1?page=2&passage=45");
    expect(await screen.findByText("Page 2 sur 2")).toBeInTheDocument();
    expect(await screen.findAllByTestId("zone-passage")).toHaveLength(2);
    expect(screen.getByText("Absence d'indices d'infestation de termites.")).toBeInTheDocument();
    expect(
      screen.getByText("Passage cité : encadré en pointillés sur cette page."),
    ).toBeInTheDocument();
    // No field is chosen by default: only the passage is framed.
    expect(screen.queryAllByTestId("zone")).toHaveLength(0);
    expect(screen.getByRole("img", { name: "Page 2 du document" })).toHaveAttribute(
      "src",
      "/api/rapports/1/pages/2",
    );
  });

  it("passage disparu (nouvelle extraction) : le dit et montre la page demandée", async () => {
    serveur({
      passage: {
        status: 404,
        body: { detail: "Ce passage n'existe plus dans le rapport n° 1." },
      },
    });
    renderApp("/rapports/1?page=2&passage=45");
    expect(await screen.findByText(/Ce passage n'existe plus/)).toHaveTextContent(
      "La page 2 est affichée.",
    );
    expect(screen.getByText("Page 2 sur 2")).toBeInTheDocument();
  });

  it("dans la revue aussi (relecteur)", async () => {
    mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/1/passages/45") return { body: PASSAGE };
      if (url.pathname === "/api/revue/1/verrou" && init?.method === "POST") {
        return { body: { statut: "verrouille" } };
      }
      if (url.pathname === "/api/revue/1") return { body: ecran(1) };
      return { body: SCORE };
    });
    renderApp("/revue/1?page=2&passage=45");
    expect(await screen.findAllByTestId("zone-passage")).toHaveLength(2);
    expect(screen.getByText("Page 2 sur 2")).toBeInTheDocument();
  });
});

describe("historique des valeurs", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("date, champ lisible, ancienne → nouvelle valeur, source, auteur, motif", async () => {
    serveur({ historique: HISTORIQUE });
    renderApp("/rapports/1");
    const section = (await screen.findByRole("heading", { name: "Historique des valeurs" }))
      .parentElement as HTMLElement;
    const lignes = await within(section).findAllByRole("row");
    expect(lignes).toHaveLength(3);
    expect(lignes[1]).toHaveTextContent("Surface");
    expect(lignes[1]).toHaveTextContent("64 m² → 64,5 m²");
    expect(lignes[1]).toHaveTextContent("Revue");
    expect(lignes[1]).toHaveTextContent("relecteur");
    expect(lignes[1]).toHaveTextContent("décision de revue : manuel");
    expect(lignes[2]).toHaveTextContent("VALBRUNE → Valbrune");
    expect(lignes[2]).toHaveTextContent("Administrateur");
    expect(lignes[2]).toHaveTextContent("automatique");
  });

  it("vide : « Aucune valeur modifiée depuis l'extraction. »", async () => {
    serveur();
    renderApp("/rapports/1");
    expect(
      await screen.findByText("Aucune valeur modifiée depuis l'extraction."),
    ).toBeInTheDocument();
  });
});

describe("Questions ouvert depuis l'assistant", () => {
  afterEach(() => vi.unstubAllGlobals());

  function questions() {
    return mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/requetes/schema") {
        return {
          body: {
            vue: "v_diagnostics_complets",
            colonnes: [],
            operateurs: ["="],
            max_filtres: 6,
            limite_max: 500,
            dictionnaire: { valeurs: {} },
          },
        };
      }
      return { status: 500, body: { detail: "arrêt du test" } };
    });
  }

  it("?requete= rejoue le même SQL, la question est remplie", async () => {
    const fetchMock = questions();
    renderApp("/questions?q=Combien+de+DPE+%3F&requete=9");
    expect(await screen.findByDisplayValue("Combien de DPE ?")).toBeInTheDocument();
    await waitFor(() =>
      expect(fetchMock.mock.calls.map(([u]) => String(u))).toContain("/api/requetes/9/rejouer"),
    );
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/requetes/question"))).toBe(
      false,
    );
  });

  it("?q= seul (visiteur) : la question est posée", async () => {
    const fetchMock = questions();
    renderApp("/questions?q=Combien+de+DPE+%3F");
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith("/api/requetes/question"))).toBe(
        true,
      ),
    );
  });
});
