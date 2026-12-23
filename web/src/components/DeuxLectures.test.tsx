// Two readings of a critical field that differ (#225): review and detail screens.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ChampDeuxLectures, EcranRevue, RapportDetail, Zone } from "../api/client";
import { RELECTEUR, SCORE, detail, ecran } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

function zone(page: number, x0 = 100): Zone {
  return { page, x0, top: 100, x1: x0 + 20, bottom: 110, largeur_page: 595, hauteur_page: 842 };
}

function lectures(over: Partial<ChampDeuxLectures> = {}): ChampDeuxLectures {
  return {
    champ: "resultat.classe_energie",
    libelle: "Classe énergie",
    premiere: { valeur: "D", a_reprendre: "D", zones: [zone(1)] },
    seconde: { valeur: "E", a_reprendre: "E", zones: [zone(1, 400)] },
    a_trancher: true,
    valeur_retenue: null,
    modifiable: true,
    unite_saisie: null,
    ...over,
  };
}

function serveur(revue: Partial<EcranRevue>, fiche: Partial<RapportDetail> = {}) {
  return mockFetch((url, init) => {
    const method = init?.method ?? "GET";
    if (url.pathname === "/api/moi") return { body: RELECTEUR };
    if (url.pathname === "/api/rapports/1/score") return { body: SCORE };
    if (url.pathname.endsWith("/historique")) return { body: [] };
    if (url.pathname === "/api/revue/1/verrou" && method === "POST") {
      return { body: { verrou_par: "relecteur" } };
    }
    if (url.pathname === "/api/revue/1/decisions") {
      return { status: 409, body: { detail: "Refus de test." } }; // the screen stays open
    }
    if (url.pathname === "/api/revue/1") return { body: ecran(1, { desaccords: [], ...revue }) };
    return { body: { ...detail(1), ...fiche } };
  });
}

const groupe = () => screen.findByRole("group", { name: "Classe énergie" });
const saisie = (bloc: HTMLElement) => within(bloc).getByRole<HTMLInputElement>("textbox");

describe("Deux lectures en désaccord", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("montre et encadre les deux lectures, sans rien présélectionner", async () => {
    serveur({ lectures: [lectures()] });
    renderApp("/revue/1");

    const bloc = await groupe();
    expect(within(bloc).getByText("1re lecture")).toBeInTheDocument();
    expect(within(bloc).getByText("2de lecture")).toBeInTheDocument();
    expect(saisie(bloc)).toHaveValue("");
    for (const bouton of within(bloc).getAllByRole("button", { name: /^Reprendre/ })) {
      expect(bouton).toHaveAttribute("aria-pressed", "false");
    }
    // Each frame carries its name, not only a colour; the sentence says it as well.
    expect(screen.getByTestId("zone-lecture-1")).toHaveTextContent("1re lecture");
    expect(screen.getByTestId("zone-lecture-2")).toHaveTextContent("2de lecture");
    expect(screen.queryByTestId("zone")).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Classe énergie : 1re lecture, encadrée sur cette page ; 2de lecture, encadrée sur cette page.",
      ),
    ).toBeInTheDocument();
  });

  it("reprend une lecture d'un clic, laisse la corriger, n'envoie rien avant la validation", async () => {
    const fetchMock = serveur({ lectures: [lectures()] });
    const decisions = () =>
      fetchMock.mock.calls.filter(([u]) => String(u).includes("/decisions"));
    renderApp("/revue/1");

    const bloc = await groupe();
    const reprendre = within(bloc).getByRole("button", { name: "Reprendre E (2de lecture, Classe énergie)" });
    await waitFor(() => expect(reprendre).toBeEnabled()); // the lock is taken
    fireEvent.click(reprendre);
    expect(saisie(bloc)).toHaveValue("E");
    expect(reprendre).toHaveAttribute("aria-pressed", "true");
    fireEvent.change(saisie(bloc), { target: { value: "C" } });
    expect(reprendre).toHaveAttribute("aria-pressed", "false");
    expect(decisions()).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la décision" }));
    await waitFor(() => expect(decisions()).toHaveLength(1));
    expect(JSON.parse(String(decisions()[0]?.[1]?.body))).toEqual({
      decisions: [{ champ: "resultat.classe_energie", choix: "manuel", valeur_saisie: "C" }],
    });
  });

  it("deux zones sur des pages différentes : un lien mène à chacune", async () => {
    serveur({ lectures: [lectures({ seconde: { valeur: "E", a_reprendre: "E", zones: [zone(2)] } })] });
    renderApp("/revue/1");

    const bloc = await groupe();
    expect(screen.getByText(/1re lecture, encadrée sur cette page ; 2de lecture, page 2\./)).toBeInTheDocument();
    expect(screen.queryByTestId("zone-lecture-2")).not.toBeInTheDocument();
    fireEvent.click(within(bloc).getByRole("button", { name: /^Voir page 2/ }));
    expect(screen.getByText("Page 2 sur 2")).toBeInTheDocument();
    expect(screen.getByTestId("zone-lecture-2")).toBeInTheDocument();
    expect(screen.queryByTestId("zone-lecture-1")).not.toBeInTheDocument();
  });

  it("lecture vide et zone introuvable : dit en mots, sans bouton Reprendre", async () => {
    serveur({
      lectures: [
        lectures({
          premiere: { valeur: "D", a_reprendre: "D", zones: [] },
          seconde: { valeur: null, a_reprendre: null, zones: [] },
        }),
      ],
    });
    renderApp("/revue/1");

    const bloc = await groupe();
    expect(within(bloc).getByText("non lue")).toBeInTheDocument();
    expect(within(bloc).getByText("Zone introuvable")).toBeInTheDocument();
    expect(within(bloc).getAllByRole("button", { name: /^Reprendre/ })).toHaveLength(1);
    // The second reading gave nothing at all: it may have failed.
    expect(screen.getByText("La 2de lecture n'a rien lu ici : elle a pu échouer.")).toBeInTheDocument();
  });

  it("ligne de liste : se reprend et s'envoie comme un autre champ, sans présélection", async () => {
    const champ = "resultat.defaillances[D07].gravite";
    const fetchMock = serveur({
      lectures: [
        lectures({
          champ,
          libelle: "Gravité de la défaillance D07",
          premiere: { valeur: "MAJEURE", a_reprendre: "MAJEURE", zones: [zone(1)] },
          seconde: { valeur: "MINEURE", a_reprendre: "MINEURE", zones: [] },
        }),
      ],
      champs: [{ champ, valeur: null, extrait: null, en_desaccord: false, modifiable: true }],
    });
    renderApp("/revue/1");

    const bloc = await screen.findByRole("group", { name: "Gravité de la défaillance D07" });
    expect(saisie(bloc)).toHaveValue("");
    expect(within(bloc).queryByText(/Autres actions/)).not.toBeInTheDocument();
    const reprendre = within(bloc).getByRole("button", { name: /^Reprendre MINEURE/ });
    await waitFor(() => expect(reprendre).toBeEnabled());
    fireEvent.click(reprendre);
    expect(saisie(bloc)).toHaveValue("MINEURE");
    // Same value in the table of every field, where an unreadable verdict is typed.
    expect(screen.getByLabelText("Corriger Gravité de la défaillance D07")).toHaveValue("MINEURE");

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la décision" }));
    const envoi = () => fetchMock.mock.calls.find(([u]) => String(u).includes("/decisions"));
    await waitFor(() => expect(envoi()).toBeDefined());
    expect(JSON.parse(String(envoi()?.[1]?.body))).toEqual({
      decisions: [{ champ, choix: "manuel", valeur_saisie: "MINEURE" }],
    });
  });

  it("ligne absente ou en double : les deux lectures, et les autres actions pour décider", async () => {
    serveur({
      lectures: [
        lectures({
          champ: "resultat.defaillances[D07].gravite",
          libelle: "Gravité de la défaillance D07",
          premiere: { valeur: null, a_reprendre: null, zones: [] },
          seconde: { valeur: "MINEURE", a_reprendre: null, zones: [zone(1)] },
          modifiable: false,
        }),
      ],
    });
    renderApp("/revue/1");

    const bloc = await screen.findByRole("group", { name: "Gravité de la défaillance D07" });
    expect(within(bloc).getByText("MINEURE")).toBeInTheDocument();
    expect(within(bloc).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(bloc).queryByRole("button", { name: /^Reprendre/ })).not.toBeInTheDocument();
    expect(within(bloc).getByText(/n'existe pas dans l'extraction.*Autres actions/)).toBeInTheDocument();
  });

  it("montant arrondi : à recopier du document, avec l'unité de la saisie", async () => {
    serveur({
      lectures: [
        lectures({
          libelle: "Total TTC",
          champ: "total_ttc",
          premiere: { valeur: "12345,7 €", a_reprendre: null, zones: [] },
          seconde: { valeur: "1250 €", a_reprendre: "1250", zones: [] },
          unite_saisie: "€",
        }),
      ],
    });
    renderApp("/revue/1");

    const bloc = await screen.findByRole("group", { name: "Total TTC" });
    expect(within(bloc).getByText(/À recopier du document/)).toBeInTheDocument();
    expect(within(bloc).getByRole("button", { name: /^Reprendre 1250 €/ })).toBeInTheDocument();
    expect(within(bloc).getByLabelText(/Valeur retenue \(en €\)/)).toBeInTheDocument();
  });

  it("rapport sans double lecture : écran inchangé", async () => {
    serveur({});
    renderApp("/revue/1");

    await screen.findByRole("heading", { name: /Confiance par champ/ });
    expect(screen.queryByText(/lectures en désaccord/)).not.toBeInTheDocument();
    expect(screen.getByTestId("zone")).toBeInTheDocument(); // the most doubtful field, as before
  });

  it("fiche : lecture seule, tant que le désaccord dure puis une fois tranché", async () => {
    const tranche = lectures({
      champ: "resultat.classe_ges",
      libelle: "Classe GES",
      a_trancher: false,
      valeur_retenue: "B",
    });
    serveur({}, { lectures: [lectures({ modifiable: false }), tranche] });
    renderApp("/rapports/1");

    const bloc = await groupe();
    expect(within(bloc).getByText(/Pas encore tranché/)).toBeInTheDocument();
    expect(within(bloc).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(bloc).queryByRole("button", { name: /^Reprendre/ })).not.toBeInTheDocument();
    expect(screen.getByTestId("zone-lecture-1")).toBeInTheDocument();
    const fait = screen.getByRole("group", { name: "Classe GES" });
    expect(within(fait).getByText(/Tranché en revue/)).toHaveTextContent("Valeur retenue : B");
  });
});
