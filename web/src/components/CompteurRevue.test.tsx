// Header counter of the review queue (issue #25). The server's answers are faked.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AttenteRelecteur } from "../api/client";
import { ANONYME, mockFetch, renderApp } from "../test-utils";
import { RELECTEUR } from "../fixtures";

function serveur(moi: unknown, attente: AttenteRelecteur) {
  return mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: moi };
    if (url.pathname === "/api/relecteur/attente") return { body: attente };
    return { body: { rapports: [], compteurs: {} } };
  });
}

describe("CompteurRevue", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("montre aux relecteurs les rapports en revue, dont ceux ouverts par un collègue", async () => {
    serveur(RELECTEUR, { en_revue: 5, disponibles: 4, verrouilles: 1 });
    renderApp("/suivi");
    const lien = await screen.findByRole("link", {
      name: "5 rapport(s) à relire, dont 1 ouvert(s) par un collègue",
    });
    expect(lien).toHaveAttribute("href", "/revue");
    expect(lien).toHaveClass("a-traiter");
  });

  it("n'ajoute rien quand aucun collègue n'a ouvert de rapport, et reste discret à 0", async () => {
    serveur(RELECTEUR, { en_revue: 0, disponibles: 0, verrouilles: 0 });
    renderApp("/suivi");
    const lien = await screen.findByRole("link", {
      name: "0 rapport(s) à relire",
    });
    expect(lien).not.toHaveClass("a-traiter");
  });

  it("n'est pas demandé aux visiteurs et aux lecteurs", async () => {
    const fetchMock = serveur(ANONYME, {
      en_revue: 3,
      disponibles: 3,
      verrouilles: 0,
    });
    renderApp("/suivi");
    await screen.findByRole("link", { name: "Se connecter" });
    expect(screen.queryByText(/à relire/)).not.toBeInTheDocument();
    const urls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.includes("/api/relecteur/attente"))).toBe(false);
  });
});
