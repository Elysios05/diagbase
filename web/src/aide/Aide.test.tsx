import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ECRANS } from "../App";
import { ANONYME, mockFetch, renderApp } from "../test-utils";
import { AIDES, aidePour } from "./index";

/** "Who am I" answers as an anonymous visitor; the follow-up list is empty. */
function serveur() {
  mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: ANONYME };
    if (url.pathname === "/api/rapports") return { body: { compteurs: {}, rapports: [] } };
    // The other screens' data are not the subject here: simply unavailable.
    return { status: 503, body: { detail: "—" } };
  });
}

const bouton = () => screen.getByRole("button", { name: "Aide sur cet écran" });
const panneau = () => screen.getByRole("complementary", { name: /^Aide/ });

describe("aide contextuelle", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("chaque écran routé a son aide, avec des étapes et 3 à 6 questions", () => {
    for (const { path } of ECRANS) {
      const aide = AIDES[path];
      expect(aide, `aucune aide pour l'écran « ${path} »`).toBeDefined();
      expect(aide?.etapes.length).toBeGreaterThan(0);
      expect(aide?.faq.length).toBeGreaterThanOrEqual(3);
      expect(aide?.faq.length).toBeLessThanOrEqual(6);
    }
    expect(aidePour("/rapports/12")?.titre).toBe("Détail d'un rapport");
    expect(aidePour("/revue/12")?.titre).toBe("Relire un rapport");
    expect(aidePour("/revue")?.titre).toBe("File de revue");
    expect(aidePour("/ailleurs")).toBeNull();
  });

  it("le bouton « ? » ouvre le panneau de l'écran courant, focus sur son titre", async () => {
    serveur();
    renderApp("/suivi");
    await screen.findByRole("heading", { level: 1, name: "Suivi des rapports" });

    expect(bouton()).toHaveAttribute("aria-expanded", "false");
    expect(bouton()).toHaveAttribute("aria-controls", "aide-panneau");
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument(); // hidden

    fireEvent.click(bouton());
    expect(bouton()).toHaveAttribute("aria-expanded", "true");
    const p = panneau();
    expect(p).toHaveAttribute("id", "aide-panneau");
    const titre = within(p).getByRole("heading", { level: 2 });
    expect(titre).toHaveTextContent("Suivi des rapports");
    expect(titre).toHaveFocus();
    expect(within(p).getAllByRole("listitem").length).toBeGreaterThan(0);
    expect(within(p).getByRole("heading", { name: "Ce que fait cet écran" })).toBeInTheDocument();
    expect(within(p).getByRole("heading", { name: "Questions fréquentes" })).toBeInTheDocument();
    expect(within(p).getByText("Que veulent dire les états ?")).toBeInTheDocument();
    // The guide link is replaced by the assistant (#156).
    expect(within(p).getByText("Cette aide ne répond pas à votre question ?")).toBeInTheDocument();
    expect(within(p).getByLabelText("Demandez à l'assistant")).toBeInTheDocument();
  });

  it("survoler ou atteindre une étape met en évidence l'élément décrit", async () => {
    serveur();
    renderApp("/suivi");
    await screen.findByRole("group", { name: "Filtrer par état" });
    fireEvent.click(bouton());

    const filtres = document.querySelector('[data-aide="suivi-filtres"]');
    expect(filtres).not.toBeNull();
    const etape = within(panneau()).getByRole("button", { name: /Choisissez un état/ });

    fireEvent.mouseEnter(etape);
    expect(filtres).toHaveClass("aide-surbrillance");
    fireEvent.mouseLeave(etape);
    expect(filtres).not.toHaveClass("aide-surbrillance");

    fireEvent.focus(etape); // reached with Tab
    expect(filtres).toHaveClass("aide-surbrillance");
    fireEvent.blur(etape);
    expect(filtres).not.toHaveClass("aide-surbrillance");

    // Closing the panel never leaves a highlight behind.
    fireEvent.focus(etape);
    fireEvent.click(within(panneau()).getByRole("button", { name: "Fermer" }));
    expect(filtres).not.toHaveClass("aide-surbrillance");
  });

  it("une étape dont l'élément n'est pas affiché le dit", async () => {
    serveur();
    renderApp("/tableau-de-bord");
    await screen.findByRole("heading", { level: 1, name: "Tableau de bord" });
    fireEvent.click(bouton());

    // A visitor is not an administrator: no self-test on the screen.
    const etape = within(panneau()).getByRole("button", { name: /Auto-test/ });
    expect(etape).toHaveAccessibleDescription("Réservé aux administrateurs.");
    fireEvent.mouseEnter(etape);
    expect(document.querySelector(".aide-surbrillance")).toBeNull();
  });

  it("Échap ferme le panneau et rend le focus au bouton ; la touche « ? » l'ouvre hors d'un champ", async () => {
    serveur();
    renderApp("/suivi");
    await screen.findByRole("heading", { level: 1, name: "Suivi des rapports" });

    fireEvent.keyDown(document.body, { key: "?" });
    expect(panneau()).toBeVisible();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    expect(bouton()).toHaveFocus();
    expect(bouton()).toHaveAttribute("aria-expanded", "false");

    // Typing "?" in a field writes it, the panel stays closed.
    const champ = document.createElement("input");
    document.body.append(champ);
    fireEvent.keyDown(champ, { key: "?" });
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    champ.remove();
  });

  it("un écran sans aide dédiée le dit", async () => {
    serveur();
    renderApp("/ecran-inconnu");
    await screen.findByText("Page introuvable.");
    fireEvent.click(bouton());
    expect(within(panneau()).getByText("Aucune aide pour cet écran.")).toBeInTheDocument();
    expect(within(panneau()).queryByRole("list")).not.toBeInTheDocument();
  });

  it("le panneau suit l'écran affiché", async () => {
    serveur();
    renderApp("/suivi");
    await screen.findByRole("heading", { level: 1, name: "Suivi des rapports" });
    fireEvent.click(bouton());
    fireEvent.click(screen.getByRole("link", { name: "Interroger" }));
    expect(within(panneau()).getByRole("heading", { level: 2 })).toHaveTextContent(
      "Interroger la base",
    );
  });
});
