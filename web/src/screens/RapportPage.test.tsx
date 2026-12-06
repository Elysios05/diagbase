import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ANONYME, mockFetch, renderApp } from "../test-utils";
import { RELECTEUR, SCORE, detail } from "../fixtures";

describe("RapportPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("montre le bien, le journal et le score expliqué", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(
      await screen.findByRole("heading", { name: "rapport_0001.pdf" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("12 rue des Tilleuls, 99001 Valbrune"),
    ).toBeInTheDocument();
    expect(screen.getByText("64 m²")).toBeInTheDocument();
    expect(screen.getByText("Structuré → À revoir")).toBeInTheDocument();

    // The explanation: synthesis, reason of a lost criterion, field in plain words, penalty.
    expect(await screen.findByText(SCORE.synthese)).toBeInTheDocument();
    const critere = screen
      .getByText("Concordance avec la référence")
      .closest("li");
    expect(critere).not.toBeNull();
    expect(
      within(critere as HTMLElement).getByText("20 / 40 pts"),
    ).toBeInTheDocument();
    expect(
      within(critere as HTMLElement).getByText(
        /Diagnostiqueur connu \(inconnu\)/,
      ),
    ).toBeInTheDocument();
    expect(
      within(critere as HTMLElement).getByText(
        "raison sociale du diagnostiqueur",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("non applicable")).toBeInTheDocument();
    expect(
      screen.getByText("Pénalité : date de visite dans le futur"),
    ).toBeInTheDocument();
    expect(screen.getByText("Date de visite absente")).toBeInTheDocument();
    // A reader cannot review: no button.
    expect(
      screen.queryByRole("link", { name: "Réviser ce rapport" }),
    ).not.toBeInTheDocument();
  });

  it("propose la revue à un relecteur", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(
      await screen.findByRole("link", { name: "Réviser ce rapport" }),
    ).toHaveAttribute("href", "/revue/1");
  });

  it("explique pourquoi le score n'est pas disponible", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/1/score") {
        return {
          status: 409,
          body: { detail: "Le rapport n° 1 n'a pas encore de score qualité." },
        };
      }
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(
      await screen.findByText(
        "Le rapport n° 1 n'a pas encore de score qualité.",
      ),
    ).toBeInTheDocument();
  });

  it("affiche l'erreur 404 du serveur", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { status: 404, body: { detail: "Rapport n° 9 introuvable." } },
    );

    renderApp("/rapports/9");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Rapport n° 9 introuvable.",
    );
  });
});
