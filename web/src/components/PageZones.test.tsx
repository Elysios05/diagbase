// Page of the PDF with the zone of each value framed, and confidence by field (#105).
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RELECTEUR, SCORE, detail, ecran } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

function serveur() {
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return { body: { verrou_par: "relecteur" } };
    }
    if (url.pathname === "/api/revue/1") return { body: ecran(1) };
    return { body: detail(1) };
  });
}

function liste() {
  return within(screen.getByRole("region", { name: "Confiance par champ" }));
}

describe("Zones et confiance par champ", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("revue : les champs du plus douteux au plus sûr, avec le niveau écrit en toutes lettres", async () => {
    serveur();
    renderApp("/revue/1");

    await screen.findByRole("heading", { name: /Confiance par champ/ });
    const boutons = liste().getAllByRole("button");
    expect(boutons.map((b) => b.textContent)).toEqual([
      "DouteuseRaison sociale du diagnostiqueurDiag. HirondelleEn désaccord avec la référence.",
      "À vérifierVille du bienValbruneLue par OCR.Non retrouvé dans le document",
      "SûreClasse énergieD",
    ]);
    // Page 1 first, nothing framed until a field is chosen.
    expect(screen.getByText("Page 1 sur 2")).toBeInTheDocument();
    expect(screen.queryAllByTestId("zone")).toHaveLength(0);
  });

  it("clic sur un champ : va à sa page et encadre sa zone", async () => {
    serveur();
    renderApp("/revue/1");

    fireEvent.click(await screen.findByRole("button", { name: /Classe énergie/ }));
    expect(screen.getByRole("button", { name: /Classe énergie/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Page 2 sur 2")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Page 2 du document" })).toHaveAttribute(
      "src",
      "/api/rapports/1/pages/2",
    );
    expect(screen.getByText("Classe énergie : encadré sur cette page.")).toBeInTheDocument();
    // Zone in percentages of the page: x0 = 300 of 595 points, top = 400 of 842.
    const [zone] = screen.getAllByTestId("zone");
    const pct = (v: string | undefined) => Number.parseFloat(v ?? "");
    expect(pct(zone?.style.left)).toBeCloseTo((300 / 595) * 100, 3);
    expect(pct(zone?.style.top)).toBeCloseTo((400 / 842) * 100, 3);
    expect(pct(zone?.style.width)).toBeCloseTo((30 / 595) * 100, 3);
    expect(zone).toHaveClass("bord-ok"); // the colour of the level (the word is in the list)

    // Back to page 1: the zone is on page 2, the screen says where it is.
    fireEvent.click(screen.getByRole("button", { name: "‹ Précédente" }));
    expect(screen.getByText("Page 1 sur 2")).toBeInTheDocument();
    expect(screen.queryAllByTestId("zone")).toHaveLength(0);
    expect(screen.getByText("Classe énergie : écrit page 2.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "‹ Précédente" })).toBeDisabled();

    // The doubtful field is on page 1.
    fireEvent.click(screen.getByRole("button", { name: /Raison sociale du diagnostiqueur/ }));
    expect(screen.getAllByTestId("zone")[0]).toHaveClass("bord-danger");
  });

  it("champ sans zone : « non retrouvé dans le document », rien d'encadré", async () => {
    serveur();
    renderApp("/revue/1");

    fireEvent.click(await screen.findByRole("button", { name: /Ville du bien/ }));
    expect(screen.getByText("Ville du bien : non retrouvé dans le document.")).toBeInTheDocument();
    expect(screen.getByText("Page 1 sur 2")).toBeInTheDocument();
    expect(screen.queryAllByTestId("zone")).toHaveLength(0);
  });

  it("page suivante, puis plus loin impossible", async () => {
    serveur();
    renderApp("/revue/1");

    fireEvent.click(await screen.findByRole("button", { name: "Suivante ›" }));
    expect(screen.getByText("Page 2 sur 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Suivante ›" })).toBeDisabled();
  });

  it("le PDF reste accessible : lien d'ouverture à côté de la page", async () => {
    serveur();
    renderApp("/revue/1");
    expect(await screen.findByRole("link", { name: "Ouvrir le PDF dans un nouvel onglet" })).toHaveAttribute(
      "href",
      "/api/rapports/1/document",
    );
  });

  it("détail : la même liste et la même page", async () => {
    serveur();
    renderApp("/rapports/1");

    fireEvent.click(await screen.findByRole("button", { name: /Raison sociale du diagnostiqueur/ }));
    expect(screen.getByRole("img", { name: "Page 1 du document" })).toBeInTheDocument();
    expect(screen.getAllByTestId("zone")).toHaveLength(1);
  });

  it("page impossible à afficher : le dit et renvoie vers le PDF", async () => {
    serveur();
    renderApp("/revue/1");
    const image = await screen.findByRole("img", { name: "Page 1 du document" });
    fireEvent.error(image);
    expect(
      await screen.findByText("Impossible d'afficher la page 1. Ouvrez le PDF pour la lire."),
    ).toBeInTheDocument();
  });

  it("valeurs pas encore localisées : emplacement inconnu, jamais « non retrouvé »", async () => {
    mockFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
        return { body: { verrou_par: "relecteur" } };
      }
      return { body: ecran(1, { positions: null }) };
    });
    renderApp("/revue/1");
    fireEvent.click(await screen.findByRole("button", { name: /Classe énergie/ }));
    expect(
      screen.getByText("Classe énergie : emplacement dans le document non disponible."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Non retrouvé dans le document")).not.toBeInTheDocument();
    expect(screen.queryAllByTestId("zone")).toHaveLength(0);
  });

  it("sans confiance calculée : la page seule, sans liste", async () => {
    mockFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
      if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
        return { body: { verrou_par: "relecteur" } };
      }
      return { body: ecran(1, { confiances: {}, positions: {} }) };
    });
    renderApp("/revue/1");
    expect(await screen.findByRole("img", { name: "Page 1 du document" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Confiance par champ" })).not.toBeInTheDocument();
  });
});
