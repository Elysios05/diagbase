// /aide: the user guide rendered, with the anchors of the assistant's links (issue #156).
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const GUIDE = [
  "# Guide utilisateur",
  "",
  "Introduction.",
  "",
  "## Rôles et droits",
  "",
  "Texte.",
  "",
  "## Interroger la base en français",
  "",
  "### Exporter",
  "",
  "Le bouton **Exporter**.",
].join("\n");

function serveur(guide: { status?: number; texte?: string; body?: unknown }) {
  return mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: ANONYME };
    if (url.pathname === "/api/aide/guide-utilisateur") return guide;
    return { body: {} };
  });
}

describe("AidePage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le guide mis en forme, son titre en titre de page et un sommaire", async () => {
    serveur({ texte: GUIDE });
    renderApp("/aide");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Guide utilisateur" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Rôles et droits" })).toHaveAttribute(
      "id",
      "rôles-et-droits",
    );
    expect(screen.getByRole("heading", { level: 3, name: "Exporter" })).toHaveAttribute(
      "id",
      "exporter",
    );
    const sommaire = screen.getByRole("navigation", { name: "Sommaire du guide" });
    expect(within(sommaire).getByRole("link", { name: "Rôles et droits" })).toHaveAttribute(
      "href",
      "/aide#rôles-et-droits",
    );
    expect(screen.getByRole("link", { name: "Demandez à l'assistant" })).toHaveAttribute(
      "href",
      "/assistant",
    );
  });

  it("ouverte sur une ancre (lien de l'assistant), amène la section à l'écran", async () => {
    const vu = vi.fn<(arg?: boolean | ScrollIntoViewOptions) => void>();
    Element.prototype.scrollIntoView = vu;
    serveur({ texte: GUIDE });
    renderApp("/aide#exporter");
    const titre = await screen.findByRole("heading", { level: 3, name: "Exporter" });
    expect(vu).toHaveBeenCalled();
    expect(vu.mock.contexts[0]).toBe(titre);
    expect(titre).toHaveFocus();
  });

  it("guide absent : le message du serveur", async () => {
    serveur({ status: 404, body: { detail: "Guide utilisateur introuvable." } });
    renderApp("/aide");
    expect(await screen.findByRole("alert")).toHaveTextContent("Guide utilisateur introuvable.");
  });
});
