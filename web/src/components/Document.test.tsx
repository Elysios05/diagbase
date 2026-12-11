// Word documents (#52): no PDF viewer for a .docx, its extracted text instead, and a download
// link to the original file; a PDF shows its pages as images and keeps its "open" link.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RELECTEUR, SCORE, detail, ecran } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const TEXTE = "CONSTAT DE RISQUE D'EXPOSITION AU PLOMB\nRapport fictif W1";

function serveur(format: "pdf" | "docx", texte = TEXTE) {
  // A Word document has no page to show (#105): the server says so with nb_pages = null.
  const word = format === "docx" ? { nb_pages: null, positions: null, confiances: {} } : {};
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname.endsWith("/historique")) return { body: [] };
    if (url.pathname === "/api/rapports/1/texte") return { body: { texte, ocr: false } };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return { body: { verrou_par: "relecteur" } };
    }
    if (url.pathname === "/api/revue/1") {
      return { body: ecran(1, { fichier: `constat_w1.${format}`, format, ...word }) };
    }
    return { body: { ...detail(1), fichier: `constat_w1.${format}`, format, ...word } };
  });
}

describe("Document d'origine", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("revue d'un .docx : le texte extrait à la place du lecteur PDF", async () => {
    serveur("docx");
    const { container } = renderApp("/revue/1");

    expect(await screen.findByRole("heading", { name: "Texte du document Word" })).toBeInTheDocument();
    expect(await screen.findByText(/Rapport fictif W1/)).toBeInTheDocument();
    expect(container.querySelector("iframe")).toBeNull();
    const lien = screen.getByRole("link", { name: "Télécharger le document Word" });
    expect(lien).toHaveAttribute("href", "/api/rapports/1/document");
    expect(lien).toHaveAttribute("download");
  });

  it("revue d'un PDF : la page en image et le lien d'ouverture du PDF", async () => {
    const fetchMock = serveur("pdf");
    const { container } = renderApp("/revue/1");

    expect(await screen.findByRole("link", { name: "Ouvrir le PDF dans un nouvel onglet" })).toHaveAttribute(
      "href",
      "/api/rapports/1/document",
    );
    // The page is an image rendered by the server (#105); the PDF viewer opens in a new tab.
    expect(screen.getByRole("img", { name: "Page 1 du document" })).toHaveAttribute(
      "src",
      "/api/rapports/1/pages/1",
    );
    expect(container.querySelector("iframe")).toBeNull();
    expect(screen.queryByText("Texte du document Word")).not.toBeInTheDocument();
    const urls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.includes("/texte"))).toBe(false);
  });

  it("détail d'un .docx : texte extrait et téléchargement", async () => {
    serveur("docx");
    renderApp("/rapports/1");

    expect(await screen.findByRole("link", { name: "Télécharger le document Word" })).toBeInTheDocument();
    expect(await screen.findByText(/CONSTAT DE RISQUE/)).toBeInTheDocument();
  });

  it("détail d'un .docx pas encore lu : le dit simplement", async () => {
    serveur("docx", "");
    renderApp("/rapports/1");

    expect(
      await screen.findByText("Aucun texte lu pour l'instant : le document n'a pas encore été traité."),
    ).toBeInTheDocument();
  });
});
