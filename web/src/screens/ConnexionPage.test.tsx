import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

function remplir(login: string, motDePasse: string) {
  fireEvent.change(screen.getByLabelText("Identifiant"), { target: { value: login } });
  fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: motDePasse } });
  fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
}

describe("ConnexionPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("envoie les identifiants puis ouvre la page d'accueil (tableau de bord)", async () => {
    let connecte = false;
    const fetchMock = mockFetch((url) => {
      if (url.pathname === "/api/connexion") {
        connecte = true;
        return { body: { login: "relecteur", nom: "Rémi Relecture", role: "relecteur", jeton: "x" } };
      }
      if (url.pathname === "/api/moi") {
        return connecte
          ? { body: { ...ANONYME, login: "relecteur", nom: "Rémi Relecture", role: "relecteur", authentifie: true } }
          : { body: ANONYME };
      }
      return { status: 404, body: { detail: "inconnu" } }; // the dashboard is not under test
    });

    renderApp("/connexion");
    remplir("relecteur", "relecteur");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Tableau de bord" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Rémi Relecture")).toBeInTheDocument();
    const appel = fetchMock.mock.calls.find(([u]) => String(u) === "/api/connexion");
    expect(JSON.parse(String(appel?.[1]?.body))).toEqual({
      login: "relecteur",
      mot_de_passe: "relecteur",
    });
  });

  it("mène à la connexion quand le serveur refuse les visiteurs", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: { ...ANONYME, connexion_requise: true } }
        : { status: 401, body: { detail: "Connectez-vous pour utiliser DiagBase." } },
    );

    renderApp("/suivi");
    expect(await screen.findByRole("heading", { name: "Se connecter" })).toBeInTheDocument();
    expect(await screen.findByText(/Un compte est nécessaire/)).toBeInTheDocument();
  });

  it("affiche le message du serveur si le mot de passe est faux", async () => {
    mockFetch((url) =>
      url.pathname === "/api/connexion"
        ? { status: 401, body: { detail: "Identifiant ou mot de passe incorrect." } }
        : { body: ANONYME },
    );

    renderApp("/connexion");
    remplir("lecteur", "mauvais");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Identifiant ou mot de passe incorrect.",
    );
    expect(screen.getByRole("heading", { name: "Se connecter" })).toBeInTheDocument();
  });
});
