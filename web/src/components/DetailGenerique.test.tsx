import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RapportDetail } from "../api/client";
import { SCORE, detail } from "../fixtures";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

/** A fictitious invoice as the server sends it: no property, generic fields and one list. */
function facture(): RapportDetail {
  return {
    ...detail(7),
    fichier: "facture_f001.pdf",
    type: "FACTURE",
    domaine: "factures",
    bien: null,
    diagnostics: [],
    nb_pages: null,
    champs: [
      {
        chemin: "fournisseur.raison_sociale",
        libelle: "raison sociale du fournisseur",
        valeur: "Papeterie Ventelune",
        unite: null,
      },
      { chemin: "date_facture", libelle: "date de la facture", valeur: "2026-03-01", unite: null },
      { chemin: "date_echeance", libelle: "date d'échéance", valeur: null, unite: null },
      { chemin: "total_ttc", libelle: "total TTC", valeur: 1234.5, unite: "€" },
    ],
    listes: [
      {
        chemin: "lignes",
        libelle: "lignes de la facture",
        cle: "code",
        verdict: null,
        colonnes: [
          { nom: "code", libelle: "code" },
          { nom: "designation", libelle: "désignation" },
          { nom: "prix_unitaire", libelle: "prix unitaire" },
        ],
        lignes: [
          [
            { valeur: "L01", unite: null },
            { valeur: "Stylos", unite: null },
            { valeur: 1.5, unite: "€" },
          ],
        ],
      },
      {
        chemin: "remises",
        libelle: "remises",
        cle: null,
        verdict: null,
        colonnes: [{ nom: "motif", libelle: "motif" }],
        lignes: [],
      },
    ],
  };
}

function serveur(rapport: RapportDetail) {
  mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: ANONYME };
    if (url.pathname.endsWith("/score")) return { body: SCORE };
    if (url.pathname.endsWith("/historique")) return { body: [] };
    return { body: rapport };
  });
}

describe("Détail générique d'un rapport", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("montre les champs et les listes d'une facture, sans rien cacher", async () => {
    serveur(facture());
    renderApp("/rapports/7");
    const section = await screen.findByRole("heading", {
      name: "Ce qui a été lu dans le document",
    });
    const panneau = section.closest("section") as HTMLElement;
    // Labels of the domain, first letter in capital; values the French way.
    const valeur = (libelle: string) =>
      within(panneau).getByText(libelle).nextElementSibling?.textContent;
    expect(valeur("Raison sociale du fournisseur")).toBe("Papeterie Ventelune");
    expect(valeur("Date de la facture")).toBe("01/03/2026");
    expect(valeur("Total TTC")).toBe("1\u202f234,5 €");
    // A field the AI did not read is said, never hidden.
    expect(valeur("Date d'échéance")).toBe("non lu");

    const table = within(panneau).getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Code",
      "Désignation",
      "Prix unitaire",
    ]);
    expect(within(table).getByText("1,5 €")).toHaveClass("num");
    expect(within(panneau).getByText("Aucune ligne lue.")).toBeInTheDocument();
    // The real estate sections are not shown; the type label comes from the API.
    expect(screen.queryByText("Le bien, d'après le document")).not.toBeInTheDocument();
    expect(screen.getByText("Facture")).toBeInTheDocument();
  });

  it("un rapport immobilier garde son détail habituel", async () => {
    serveur(detail(1));
    renderApp("/rapports/1");
    expect(await screen.findByText("Le bien, d'après le document")).toBeInTheDocument();
    expect(screen.queryByText("Ce qui a été lu dans le document")).not.toBeInTheDocument();
  });

  it("dit qu'un document pas encore extrait n'a rien à montrer", async () => {
    serveur({ ...facture(), champs: [], listes: [] });
    renderApp("/rapports/7");
    const section = await screen.findByRole("heading", {
      name: "Ce qui a été lu dans le document",
    });
    expect(
      within(section.closest("section") as HTMLElement).getByText("Pas encore extrait."),
    ).toBeInTheDocument();
  });
});
