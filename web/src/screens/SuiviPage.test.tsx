import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RapportResume } from "../api/client";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

function rapport(id: number, statut: RapportResume["statut"]): RapportResume {
  return {
    id,
    fichier: `rapport_${String(id).padStart(4, "0")}.pdf`,
    format: "pdf",
    statut,
    type: "DPE",
    domaine: "immobilier",
    score: statut === "COMMITTED" ? 96 : null,
    retry_structure: 0,
    retry_donnees: 1,
    depose_le: "2026-12-05T10:00:00",
    depose_par: "relecteur",
    maj_le: "2026-12-05T10:05:00",
    nb_desaccords: 0,
    erreurs_bloquantes: [],
    verrou_par: null,
    ocr: id === 2,
    cout_ia: 0.01,
    message: null,
    tiers: null,
    montant: null,
  };
}

const TOUS = [rapport(1, "COMMITTED"), rapport(2, "REVIEW_REQUIRED")];
const COMPTEURS = { COMMITTED: 1, REVIEW_REQUIRED: 1, DISCOVERED: 0 };

describe("SuiviPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("liste les rapports avec leur état et les compteurs", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { body: { compteurs: COMPTEURS, rapports: TOUS } },
    );

    renderApp("/suivi");

    const ligne = (await screen.findByText("rapport_0002.pdf")).closest("tr");
    expect(ligne).not.toBeNull();
    expect(within(ligne as HTMLElement).getByText("À revoir")).toBeInTheDocument();
    expect(within(ligne as HTMLElement).getByText("OCR")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tous\s*2/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("link", { name: "rapport_0001.pdf" })).toHaveAttribute(
      "href",
      "/rapports/1",
    );
  });

  it("filtre par état en demandant le statut au serveur", async () => {
    const fetchMock = mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      const statut = url.searchParams.get("statut");
      const rapports = statut ? TOUS.filter((r) => r.statut === statut) : TOUS;
      return { body: { compteurs: COMPTEURS, rapports } };
    });

    renderApp("/suivi");
    fireEvent.click(await screen.findByRole("button", { name: /À revoir/ }));

    expect(await screen.findByText("1 rapport(s) affiché(s) · actualisé automatiquement")).toBeInTheDocument();
    expect(screen.queryByText("rapport_0001.pdf")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("statut=REVIEW_REQUIRED"))).toBe(true);
  });

  it("dit quand la liste ne montre que les derniers rapports", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { body: { compteurs: { COMMITTED: 340, REVIEW_REQUIRED: 12 }, rapports: TOUS } },
    );

    renderApp("/suivi");

    expect(
      await screen.findByText("Les 2 derniers mis à jour sur 352 · actualisé automatiquement"),
    ).toBeInTheDocument();
  });

  it("affiche l'erreur du serveur", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { status: 500, body: { detail: "Base indisponible." } },
    );

    renderApp("/suivi");

    expect(await screen.findByRole("alert")).toHaveTextContent("Base indisponible.");
  });
});
