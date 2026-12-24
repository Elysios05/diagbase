import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ANONYME, mockFetch, renderApp } from "../test-utils";
import { etapesPourRole } from "./etapes";

const moi = (role: string) => ({
  login: `u-${role}`,
  nom: `Nom ${role}`,
  role,
  authentifie: true,
  mdp_a_changer: false,
  connexion_requise: false,
});

/** Only "who am I" answers; the other screens fail, which is fine here. */
function serveur(corps: unknown) {
  mockFetch((url) =>
    url.pathname === "/api/moi"
      ? { body: corps }
      : { status: 404, body: { detail: "inconnu" } },
  );
}

const titres = (role: string) => etapesPourRole(role).map((e) => e.titre);

describe("visite guidée", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it("a plus d'étapes pour un relecteur que pour un lecteur, et plus encore pour un administrateur", () => {
    expect(titres("lecteur")).not.toContain("Revue");
    expect(titres("relecteur")).toContain("Revue");
    expect(titres("relecteur")).toContain("Dépôt");
    expect(titres("relecteur")).not.toContain("Administration");
    expect(titres("admin")).toEqual(
      expect.arrayContaining(["Revue", "Dépôt", "Administration", "Réglages"]),
    );
  });

  it("s'ouvre toute seule à la première visite et se parcourt jusqu'au bout", async () => {
    serveur(moi("lecteur"));
    renderApp("/tableau-de-bord");

    const boite = await screen.findByRole("dialog", {
      name: "Bienvenue dans DiagBase",
    });
    expect(boite).toHaveFocus();
    const total = etapesPourRole("lecteur").length;
    expect(screen.getByText(`Étape 1 sur ${total}`)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Précédent" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
    expect(
      within(screen.getByRole("dialog")).getByRole("heading", {
        name: "Tableau de bord",
      }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Précédent" }));
    expect(
      screen.getByRole("heading", { name: "Bienvenue dans DiagBase" }),
    ).toBeInTheDocument();

    for (let i = 1; i < total; i++)
      fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
    fireEvent.click(screen.getByRole("button", { name: "Terminer" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("diagbase.visite.u-lecteur")).toBe(
      "vue",
    );
  });

  it("ne s'ouvre plus une fois vue ou passée", async () => {
    serveur(moi("lecteur"));
    const { unmount } = renderApp("/tableau-de-bord");
    fireEvent.click(
      await screen.findByRole("button", { name: "Passer la visite" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    unmount();

    renderApp("/tableau-de-bord");
    await screen.findByRole("link", { name: /Nom lecteur/ });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("se ferme avec Échap", async () => {
    serveur(moi("lecteur"));
    renderApp("/tableau-de-bord");
    await screen.findByRole("dialog");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("garde le focus dans la boîte avec Tab", async () => {
    serveur(moi("lecteur"));
    renderApp("/tableau-de-bord");
    await screen.findByRole("dialog");
    const suivant = screen.getByRole("button", { name: "Suivant" });
    suivant.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(
      screen.getByRole("button", { name: "Passer la visite" }),
    ).toHaveFocus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(suivant).toHaveFocus();
  });

  it("montre les étapes de l'administrateur", async () => {
    serveur(moi("admin"));
    renderApp("/tableau-de-bord");
    await screen.findByRole("dialog");
    const total = etapesPourRole("admin").length;
    expect(screen.getByText(`Étape 1 sur ${total}`)).toBeInTheDocument();
    for (let i = 1; i < total - 1; i++)
      fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
    expect(
      screen.getByRole("heading", { name: "Réglages" }),
    ).toBeInTheDocument();
  });

  it("ne s'ouvre pas pour un visiteur non connecté", async () => {
    serveur(ANONYME);
    renderApp("/tableau-de-bord");
    await screen.findByRole("link", { name: "Se connecter" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("ne s'ouvre pas toute seule dans un navigateur automatisé (e2e, captures)", async () => {
    Object.defineProperty(navigator, "webdriver", {
      value: true,
      configurable: true,
    });
    serveur(moi("lecteur"));
    renderApp("/tableau-de-bord");
    await screen.findByRole("link", { name: /Nom lecteur/ });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    Reflect.deleteProperty(navigator, "webdriver");
  });

  it("ne plante pas quand le stockage du navigateur est indisponible", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("bloqué");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("bloqué");
    });
    serveur(moi("lecteur"));
    renderApp("/tableau-de-bord");
    await screen.findByRole("link", { name: /Nom lecteur/ });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // By hand it still works, and closing does not fail.
    fireEvent.click(screen.getByRole("link", { name: /Nom lecteur/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Lancer la visite" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Passer la visite" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it("se relance et se désactive depuis « Mon compte »", async () => {
    window.localStorage.setItem("diagbase.visite.u-lecteur", "vue");
    serveur(moi("lecteur"));
    renderApp("/compte");

    const casePreference = await screen.findByRole("checkbox", {
      name: /Ouvrir la visite/,
    });
    expect(casePreference).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Lancer la visite" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Passer la visite" }));
    expect(window.localStorage.getItem("diagbase.visite.u-lecteur")).toBe(
      "vue",
    );

    fireEvent.click(casePreference); // turn automatic opening back on
    expect(window.localStorage.getItem("diagbase.visite.u-lecteur")).toBeNull();
    fireEvent.click(casePreference); // and off again
    expect(window.localStorage.getItem("diagbase.visite.u-lecteur")).toBe(
      "vue",
    );
  });
});
