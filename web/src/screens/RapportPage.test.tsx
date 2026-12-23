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
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(await screen.findByRole("heading", { name: "rapport_0001.pdf" })).toBeInTheDocument();
    expect(screen.getByText("12 rue des Tilleuls, 99001 Valbrune")).toBeInTheDocument();
    expect(screen.getByText("64 m²")).toBeInTheDocument();
    expect(screen.getByText("Structuré → À revoir")).toBeInTheDocument();

    // The explanation: synthesis, reason of a lost criterion, field in plain words, penalty.
    expect(await screen.findByText(SCORE.synthese)).toBeInTheDocument();
    const critere = screen.getByText("Concordance avec la référence").closest("li");
    expect(critere).not.toBeNull();
    expect(within(critere as HTMLElement).getByText("20 / 40 pts")).toBeInTheDocument();
    expect(within(critere as HTMLElement).getByText(/Diagnostiqueur connu \(inconnu\)/)).toBeInTheDocument();
    expect(within(critere as HTMLElement).getByText("raison sociale du diagnostiqueur")).toBeInTheDocument();
    expect(screen.getByText("non applicable")).toBeInTheDocument();
    expect(screen.getByText("Pénalité : date de visite dans le futur")).toBeInTheDocument();
    expect(screen.getByText("Date de visite absente")).toBeInTheDocument();
    // A reader cannot review: no button.
    expect(screen.queryByRole("link", { name: "Relire ce rapport" })).not.toBeInTheDocument();
    // A single file: nothing about a bundle.
    expect(screen.queryByText(/Extrait de la liasse/)).not.toBeInTheDocument();
  });

  it("dit de quelle liasse vient le rapport et permet de l'ouvrir en entier", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/51/score") return { body: SCORE };
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return {
        body: {
          ...detail(51),
          liasse: { id: 4, fichier: "dossier_vente.pdf", nb_pages: 12, page_debut: 5, page_fin: 7 },
        },
      };
    });

    renderApp("/rapports/51");

    expect(
      await screen.findByText("Extrait de la liasse « dossier_vente.pdf », pages 5–7"),
    ).toBeInTheDocument();
    const lien = screen.getByRole("link", { name: "Ouvrir la liasse entière (12 pages)" });
    expect(lien).toHaveAttribute("href", "/api/rapports/51/liasse");
    expect(lien).toHaveAttribute("target", "_blank");
  });

  it("propose la revue à un relecteur", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(await screen.findByRole("link", { name: "Relire ce rapport" })).toHaveAttribute(
      "href",
      "/revue/1",
    );
  });

  it("dit « non vérifié contre un registre » sans référence (#219)", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/1/score") {
        return { body: { ...SCORE, non_verifie_registre: ["diagnostiqueur", "bien"] } };
      }
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    const note = await screen.findByRole("note");
    expect(
      within(note).getByRole("heading", { name: "Non vérifié contre un registre" }),
    ).toBeInTheDocument();
    expect(note).toHaveTextContent("diagnostiqueur, bien : aucune référence pour le comparer");
  });

  it("n'affiche pas la mention quand tout est vérifié", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return { body: detail(1) };
    });
    renderApp("/rapports/1");
    expect(await screen.findByText(SCORE.synthese)).toBeInTheDocument();
    expect(screen.queryByText("Non vérifié contre un registre")).not.toBeInTheDocument();
  });

  it("explique pourquoi le score n'est pas disponible", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: ANONYME };
      if (url.pathname === "/api/rapports/1/score") {
        return { status: 409, body: { detail: "Le rapport n° 1 n'a pas encore de score qualité." } };
      }
      if (url.pathname.endsWith("/historique")) return { body: [] };
      return { body: detail(1) };
    });

    renderApp("/rapports/1");

    expect(
      await screen.findByText("Le rapport n° 1 n'a pas encore de score qualité."),
    ).toBeInTheDocument();
  });

  it("affiche l'erreur 404 du serveur", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : { status: 404, body: { detail: "Rapport n° 9 introuvable." } },
    );

    renderApp("/rapports/9");

    expect(await screen.findByRole("alert")).toHaveTextContent("Rapport n° 9 introuvable.");
  });
});
