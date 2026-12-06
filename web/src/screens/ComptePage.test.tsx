import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const LECTRICE = {
  login: "lea",
  nom: "Léa Lecture",
  role: "lecteur",
  authentifie: true,
  mdp_a_changer: false,
};

function remplir(actuel: string, nouveau: string, confirmation: string) {
  fireEvent.change(screen.getByLabelText("Mot de passe actuel"), {
    target: { value: actuel },
  });
  fireEvent.change(screen.getByLabelText("Nouveau mot de passe"), {
    target: { value: nouveau },
  });
  fireEvent.change(screen.getByLabelText("Confirmation"), {
    target: { value: confirmation },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Changer le mot de passe" }),
  );
}

describe("ComptePage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("s'ouvre en cliquant sur son nom dans le bandeau et montre le compte", async () => {
    mockFetch(
      (url) =>
        url.pathname === "/api/moi"
          ? { body: LECTRICE }
          : { status: 404, body: { detail: "inconnu" } }, // the dashboard is not under test
    );

    renderApp("/tableau-de-bord");
    fireEvent.click(await screen.findByRole("link", { name: /Léa Lecture/ }));

    expect(
      await screen.findByRole("heading", { name: "Mon compte" }),
    ).toBeInTheDocument();
    expect(screen.getByText("lea")).toBeInTheDocument();
    expect(screen.getByText(/Au moins 10 caractères/)).toBeInTheDocument();
  });

  it("envoie l'actuel et le nouveau mot de passe puis confirme le changement", async () => {
    const fetchMock = mockFetch((url) =>
      url.pathname === "/api/moi/mot-de-passe"
        ? { body: { statut: "mot de passe changé" } }
        : { body: LECTRICE },
    );

    renderApp("/compte");
    await screen.findByRole("heading", { name: "Mon compte" });
    remplir("ancien-2026", "Nouveau-2026x", "Nouveau-2026x");

    expect(await screen.findByText("Mot de passe changé.")).toBeInTheDocument();
    const appel = fetchMock.mock.calls.find(
      ([u]) => String(u) === "/api/moi/mot-de-passe",
    );
    expect(appel?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(appel?.[1]?.body))).toEqual({
      actuel: "ancien-2026",
      nouveau: "Nouveau-2026x",
    });
    expect(screen.getByLabelText("Nouveau mot de passe")).toHaveValue("");
  });

  it("vérifie la confirmation dans le navigateur, sans appeler le serveur", async () => {
    const fetchMock = mockFetch(() => ({ body: LECTRICE }));

    renderApp("/compte");
    await screen.findByRole("heading", { name: "Mon compte" });
    remplir("ancien-2026", "Nouveau-2026x", "Autre-2026xx");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "La confirmation ne correspond pas au nouveau mot de passe.",
    );
    expect(
      fetchMock.mock.calls.some(([u]) => String(u) === "/api/moi/mot-de-passe"),
    ).toBe(false);
  });

  it("affiche le refus du serveur tel quel", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi/mot-de-passe"
        ? { status: 400, body: { detail: "mot de passe actuel incorrect" } }
        : { body: LECTRICE },
    );

    renderApp("/compte");
    await screen.findByRole("heading", { name: "Mon compte" });
    remplir("faux-2026xx", "Nouveau-2026x", "Nouveau-2026x");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "mot de passe actuel incorrect",
    );
    expect(screen.queryByText("Mot de passe changé.")).not.toBeInTheDocument();
  });

  it("invite un visiteur non connecté à se connecter", async () => {
    mockFetch(() => ({ body: ANONYME }));

    renderApp("/compte");

    expect(
      await screen.findByRole("link", { name: "Connectez-vous" }),
    ).toHaveAttribute("href", "/connexion");
    expect(
      screen.queryByLabelText("Mot de passe actuel"),
    ).not.toBeInTheDocument();
  });

  it("rappelle un mot de passe provisoire ailleurs que sur « Mon compte »", async () => {
    let provisoire = true;
    mockFetch((url) => {
      if (url.pathname === "/api/moi/mot-de-passe") {
        provisoire = false;
        return { body: { statut: "mot de passe changé" } };
      }
      if (url.pathname === "/api/moi")
        return { body: { ...LECTRICE, mdp_a_changer: provisoire } };
      return { status: 404, body: { detail: "inconnu" } };
    });

    renderApp("/suivi");
    const bandeau = await screen.findByText(
      /Votre mot de passe est provisoire/,
    );
    fireEvent.click(
      within(bandeau).getByRole("link", { name: "Choisissez-en un nouveau" }),
    );

    await screen.findByRole("heading", { name: "Mon compte" });
    expect(
      screen.queryByText(/Votre mot de passe est provisoire/),
    ).not.toBeInTheDocument();
    remplir("Provisoire-1", "Nouveau-2026x", "Nouveau-2026x");
    expect(await screen.findByText("Mot de passe changé.")).toBeInTheDocument();
  });
});
