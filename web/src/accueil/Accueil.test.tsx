// Home page of a domain and theme (issue #226): headline, numbers of the domain, priorities
// (review queue for reviewers, follow-up list for readers), domain block, accent and dark
// mode. The server's answers are faked (fictitious data).
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TableauDeBord } from "../api/client";
import { activite, entree, RELECTEUR, resume } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const LECTEUR = { ...RELECTEUR, login: "lecteur", nom: "Lecteur démo", role: "lecteur" };

const TABLEAU: TableauDeBord = {
  nb_rapports: 30,
  volumes: { REVIEW_REQUIRED: 7, COMMITTED: 20, REJECTED: 1 },
  en_cours: 2,
  termines: 21,
  valides_auto: 13,
  taux_validation_auto: 0.43,
  seuil_qualite: 60,
  file_de_revue: 7,
  plus_ancien_en_revue_jours: 1,
  cout_ia_total: 0.5,
  cout_ia_par_rapport: 0.0167,
  worker_dernier_battement_s: 3,
  scores_par_jour: [],
  scores_par_type: {},
  diagnostics_par_type: { FACTURE: 18, AVOIR: 2 },
  expirent_sous_90_jours: 4,
  alias: { nombre: 2, utilisations: 4 },
  alertes_derive: [],
  seuil_derive_points: 10,
  alertes_workers: [],
  alerte_worker_delai_minutes: 5,
  activite: activite(),
  indicateur: null,
};

function serveur(moi: object, tableau: TableauDeBord = TABLEAU) {
  return mockFetch((url) => {
    switch (url.pathname) {
      case "/api/moi":
        return { body: moi };
      case "/api/tableau-de-bord":
        return { body: tableau };
      case "/api/revue":
        return {
          body: {
            regle: "Les plus anciens d'abord.",
            rapports: [
              {
                ...entree(33, 1, 3),
                type: "FACTURE",
                nb_desaccords: 1,
                tiers: "Papeterie Ventelune",
                montant: 1284,
              },
              { ...entree(34, 2, 1), type: "AVOIR", erreurs_bloquantes: ["total incohérent"] },
            ],
          },
        };
      case "/api/rapports":
        return { body: { compteurs: {}, rapports: [resume(12, { nb_desaccords: 2 })] } };
      default:
        return { status: 404, body: { detail: "inconnu" } };
    }
  });
}

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("Accueil d'un domaine", () => {
  it("montre au relecteur les factures à trancher, dans l'ordre de la file", async () => {
    window.localStorage.setItem("diagbase.domaine", "factures");
    const fetchMock = serveur(RELECTEUR);
    const { container } = renderApp("/tableau-de-bord");

    expect(
      await screen.findByRole("heading", { level: 1, name: "7 factures attendent votre décision" }),
    ).toBeInTheDocument();
    // The accent of the domain applies to the whole app.
    expect(container.querySelector(".app")).toHaveAttribute("data-domaine", "factures");
    expect(screen.getByRole("link", { name: "Déposer des factures" })).toHaveAttribute(
      "href",
      "/depot",
    );

    const priorites = screen.getByRole("region", { name: "À traiter en priorité" });
    const [, premiere, seconde, ...reste] = await within(priorites).findAllByRole("row");
    expect(reste).toHaveLength(0); // header + 2 reports
    if (!premiere || !seconde) throw new Error("deux lignes attendues");
    expect(within(premiere).getByRole("link", { name: "rapport_0033.pdf" })).toHaveAttribute(
      "href",
      "/revue/33",
    );
    expect(within(premiere).getByText("1 écart à trancher")).toBeInTheDocument();
    expect(within(seconde).getByText("1 erreur bloquante")).toBeInTheDocument();
    expect(within(seconde).getByText("Avoir")).toBeInTheDocument();
    // Supplier and amount as read; what was not read is said so, never shown as 0 €.
    expect(within(premiere).getByRole("cell", { name: "Papeterie Ventelune" })).toBeInTheDocument();
    expect(within(premiere).getByRole("cell", { name: /^1\s284,00\s€$/ })).toBeInTheDocument();
    expect(within(seconde).getByRole("cell", { name: "Non lu" })).toBeInTheDocument();
    expect(within(seconde).getByRole("cell", { name: "montant non lu" })).toBeInTheDocument();
    expect(within(priorites).getByText(/à vérifier pendant la revue/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/revue?domaine=factures"))).toBe(
      true,
    );

    // Invoices have no validity: the fourth number is the rejected ones.
    expect(screen.getByText("Rejetés")).toBeInTheDocument();
    expect(screen.queryByText("Expirent sous 90 jours")).not.toBeInTheDocument();
    // The block of the domain: what the review learnt, documents by type.
    expect(screen.getByRole("heading", { name: "La revue apprend" })).toBeInTheDocument();
    expect(screen.getByText("réutilisées 4 fois sur d'autres factures")).toBeInTheDocument();
    const types = screen.getByRole("region", { name: "Documents par type" });
    expect(within(types).getByText("Sur les 20 documents versés")).toBeInTheDocument();
    expect(within(types).getByText("Facture")).toBeInTheDocument();
  });

  it("montre au lecteur les rapports qui attendent une relecture, sans la file de revue", async () => {
    window.localStorage.setItem("diagbase.domaine", "immobilier");
    const fetchMock = serveur(LECTEUR, { ...TABLEAU, diagnostics_par_type: { DPE: 5 } });
    renderApp("/tableau-de-bord");

    expect(
      await screen.findByRole("heading", { level: 1, name: "7 diagnostics attendent une relecture" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ouvrir la revue" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Déposer des diagnostics" })).not.toBeInTheDocument();
    const priorites = screen.getByRole("region", { name: "À traiter en priorité" });
    expect(await within(priorites).findByRole("link", { name: "rapport_0012.pdf" })).toHaveAttribute(
      "href",
      "/rapports/12",
    );
    expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith("/api/revue"))).toBe(false);
    expect(screen.getByText("Expirent sous 90 jours")).toBeInTheDocument();
    const types = screen.getByRole("region", { name: "Diagnostics par type" });
    // Fewer diagnostics than reports committed is normal, and the label says why.
    expect(within(types).getByText(/^Sur 5 diagnostics en base ; .* compte une fois$/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Essayer l'assistant" })).toHaveAttribute(
      "href",
      "/assistant",
    );
  });

  it("dit quand rien n'attend de décision", async () => {
    serveur(RELECTEUR, { ...TABLEAU, file_de_revue: 0 });
    renderApp("/tableau-de-bord");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Rien n'attend de décision pour l'instant",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Tous les domaines")).toBeInTheDocument();
  });
});

describe("Activité et indicateur du domaine", () => {
  const DPE: NonNullable<TableauDeBord["indicateur"]> = {
    titre: "Classes énergie des DPE",
    unite: "documents",
    document: "DPE versé",
    documents: "DPE versés",
    nb_documents: 5,
    sans_valeur: 1,
    lignes: [
      { code: "A", libelle: "Classe A", valeur: 0, nombre: 0 },
      { code: "F", libelle: "Classe F", valeur: 4, nombre: 4 },
    ],
    lignes_masquees: 0,
    chiffre: null,
    chiffre_libelle: null,
    en_revue: 2,
  };

  it("trace les 30 derniers jours et donne les mêmes chiffres dans un tableau", async () => {
    const derniers = [
      { deposes: 4, verses: 1, en_revue: 3 },
      { deposes: 2, verses: 2, en_revue: 1 },
    ];
    serveur(RELECTEUR, { ...TABLEAU, activite: activite(derniers) });
    const { container } = renderApp("/tableau-de-bord");

    expect(await screen.findByText("Déposés en 30 jours : 6")).toBeInTheDocument();
    expect(screen.getByText("Versés en 30 jours : 3")).toBeInTheDocument();
    expect(screen.getByText("Au plus haut en 30 jours : 3")).toBeInTheDocument();
    const courbes = container.querySelectorAll("svg.courbe");
    expect(courbes).toHaveLength(3);
    for (const courbe of courbes) expect(courbe).toHaveAttribute("aria-hidden", "true");

    fireEvent.click(screen.getByText("Voir l'activité jour par jour"));
    const jour = screen.getByRole("row", { name: /23\/12\/2026/ });
    expect(within(jour).getAllByRole("cell").map((c) => c.textContent)).toEqual(["2", "2", "1"]);
  });

  it("ne trace rien sans données et ne confond pas inconnu et zéro", async () => {
    serveur(RELECTEUR, {
      ...TABLEAU,
      activite: activite([{ verses: 1, en_revue: 1 }, { verses: 2 }], { verses: null, en_revue: null }),
    });
    const { container } = renderApp("/tableau-de-bord");
    expect(await screen.findByText("Aucun dépôt en 30 jours")).toBeInTheDocument();
    expect(screen.getByText("Versés depuis le 22/12/2026 : 3")).toBeInTheDocument();
    // Only the two known days are drawn.
    const points = container.querySelector("svg.courbe polyline")?.getAttribute("points");
    expect(points?.split(" ")).toHaveLength(2);
    expect(screen.getByRole("row", { name: /24\/11\/2026/ })).toHaveTextContent("0——");
  });

  it("montre les classes des DPE versés et annonce ce qui n'est pas compté", async () => {
    window.localStorage.setItem("diagbase.domaine", "immobilier");
    serveur(LECTEUR, { ...TABLEAU, indicateur: DPE });
    renderApp("/tableau-de-bord");
    const bloc = await screen.findByRole("region", { name: "Classes énergie des DPE" });
    expect(within(bloc).getByText("Sur 5 DPE versés")).toBeInTheDocument();
    expect(within(bloc).getByText("Classe F").closest("li")).toHaveTextContent("4");
    expect(
      within(bloc).getByText("Non comptés : 1 sans valeur lue ; 2 en revue, pas encore vérifiés."),
    ).toBeInTheDocument();
  });

  it("montre des montants, et un tiret quand la valeur est inconnue", async () => {
    window.localStorage.setItem("diagbase.domaine", "baux");
    serveur(LECTEUR, {
      ...TABLEAU,
      indicateur: {
        ...DPE,
        titre: "Loyer moyen",
        unite: "€/mois",
        sans_valeur: 0,
        en_revue: 0,
        chiffre: 650,
        chiffre_libelle: "par mois, hors charges",
        lignes: [
          { code: "BAIL_VIDE", libelle: "Bail vide", valeur: 650, nombre: 2 },
          { code: "BAIL_MEUBLE", libelle: "Bail meublé", valeur: null, nombre: 0 },
        ],
      },
    });
    renderApp("/tableau-de-bord");
    const bloc = await screen.findByRole("region", { name: "Loyer moyen" });
    const [vide, meuble] = within(bloc).getAllByRole("listitem");
    expect(vide).toHaveTextContent(/650,00\s€$/);
    expect(meuble).toHaveTextContent(/—$/);
    expect(within(bloc).queryByText(/Non comptés/)).not.toBeInTheDocument();
  });

  it("nomme les fournisseurs, même quand leur code est un seul chiffre", async () => {
    window.localStorage.setItem("diagbase.domaine", "factures");
    serveur(LECTEUR, {
      ...TABLEAU,
      indicateur: {
        ...DPE,
        titre: "Montants par fournisseur",
        unite: "€",
        lignes: [{ code: "3", libelle: "Menuiserie Hautrive", valeur: 720, nombre: 1 }],
        lignes_masquees: 1,
      },
    });
    renderApp("/tableau-de-bord");
    const bloc = await screen.findByRole("region", { name: "Montants par fournisseur" });
    expect(within(bloc).getByRole("listitem")).toHaveTextContent(
      /^Menuiserie Hautrive · 1 document720,00\s€$/,
    );
    expect(within(bloc).getByText("et 1 autre, compté dans le total")).toBeInTheDocument();
  });

  it("dit quand rien n'est encore versé", async () => {
    window.localStorage.setItem("diagbase.domaine", "immobilier");
    serveur(LECTEUR, {
      ...TABLEAU,
      nb_rapports: 0,
      termines: 0,
      indicateur: { ...DPE, nb_documents: 0, sans_valeur: 0, en_revue: 0 },
    });
    renderApp("/tableau-de-bord");
    const bloc = await screen.findByRole("region", { name: "Classes énergie des DPE" });
    expect(within(bloc).getByText(/Pas encore de données/)).toBeInTheDocument();
    expect(within(bloc).queryByRole("list")).not.toBeInTheDocument();
    expect(screen.getAllByText("Pas encore de données")).toHaveLength(3);
  });
});

describe("Thème clair / sombre", () => {
  it("bascule et mémorise le choix", async () => {
    serveur(RELECTEUR);
    const { container } = renderApp("/tableau-de-bord");
    const app = container.querySelector(".app");
    expect(app).toHaveAttribute("data-theme", "clair");

    fireEvent.click(await screen.findByRole("button", { name: "Passer en mode sombre" }));
    expect(app).toHaveAttribute("data-theme", "sombre");
    expect(window.localStorage.getItem("diagbase.theme")).toBe("sombre");

    fireEvent.click(screen.getByRole("button", { name: "Passer en mode clair" }));
    expect(app).toHaveAttribute("data-theme", "clair");
    expect(window.localStorage.getItem("diagbase.theme")).toBe("clair");
  });

  it("suit le réglage du système tant que rien n'est choisi", async () => {
    vi.stubGlobal(
      "matchMedia",
      (requete: string) =>
        ({
          matches: requete === "(prefers-color-scheme: dark)",
          addEventListener: () => {},
          removeEventListener: () => {},
        }) as unknown as MediaQueryList,
    );
    serveur(RELECTEUR);
    const { container } = renderApp("/tableau-de-bord");
    await screen.findByRole("button", { name: "Passer en mode clair" });
    expect(container.querySelector(".app")).toHaveAttribute("data-theme", "sombre");
  });

  it("reprend le choix mémorisé plutôt que le système", async () => {
    window.localStorage.setItem("diagbase.theme", "sombre");
    serveur(RELECTEUR);
    const { container } = renderApp("/tableau-de-bord");
    await screen.findByRole("button", { name: "Passer en mode clair" });
    expect(container.querySelector(".app")).toHaveAttribute("data-theme", "sombre");
  });
});
