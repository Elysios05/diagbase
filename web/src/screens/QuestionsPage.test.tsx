// Questions screen: ask in French, see what was understood, the rows, their completeness,
// a refusal explained, the expert mode, the replay and the export.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Historique, ReponseRequete, SchemaRequetes } from "../api/client";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

/** Synthetic answer: two rows, one with an empty "lot". */
function reponse(over: Partial<ReponseRequete> = {}): ReponseRequete {
  return {
    ok: true,
    sql: "SELECT diagnostic_id, ville, lot, classe, est_valide, rapport_id FROM v_diagnostics_complets LIMIT 500",
    reformulation: "Diagnostics à Valbrune.",
    source: "mock",
    colonnes: ["diagnostic_id", "ville", "lot", "classe", "est_valide", "rapport_id"],
    libelles: {
      diagnostic_id: "N° du diagnostic",
      ville: "Ville",
      lot: "Lot",
      classe: "Classe énergie",
      est_valide: "Encore valide",
      rapport_id: "N° du rapport",
    },
    lignes: [
      [1, "Valbrune", "12", "F", true, 31],
      [2, "Valbrune", null, "C", false, 32],
    ],
    nb_lignes: 2,
    tronque: false,
    completude: {
      nb_lignes_incompletes: 1,
      colonnes_avec_vides: ["lot"],
      detail_colonnes: [{ colonne: "lot", nb_vides: 1, nb_lignes: 2, pourcentage: 50 }],
    },
    question: "diagnostics à Valbrune",
    variantes: [],
    variantes_appliquees: [],
    valeurs_proches: [],
    dictionnaire_genere_le: "2026-12-06T09:00:00",
    requete_id: 5,
    execute_le: "2026-12-06T09:00:01+00:00",
    ...over,
  };
}

const HISTORIQUE: Historique = {
  requetes: [
    {
      id: 4,
      horodatage: "2026-12-05T17:30:00",
      utilisateur: "anonyme",
      question: "Quels DPE sont classés F ou G ?",
      sql: "SELECT …",
      accepte: true,
      motif_refus: null,
      nb_lignes: 3,
    },
    {
      id: 3,
      horodatage: "2026-12-05T17:20:00",
      utilisateur: "anonyme",
      question: "tout effacer",
      sql: "DELETE FROM rapports",
      accepte: false,
      motif_refus: "Requête refusée par le garde-fou : seules les lectures sont permises.",
      nb_lignes: null,
    },
  ],
};

const SCHEMA: SchemaRequetes = {
  vue: "v_diagnostics_complets",
  colonnes: [
    { nom: "ville", libelle: "Ville", description: "ville", type: "texte" },
    { nom: "classe", libelle: "Classe énergie", description: "classe énergie DPE (A à G)", type: "texte" },
    { nom: "est_valide", libelle: "Encore valide", description: "vrai si encore valide aujourd'hui", type: "booleen" },
    { nom: "lot", libelle: "Lot", description: "numéro de lot", type: "texte" },
  ],
  operateurs: ["=", "!=", "parmi", "est_vide"],
  max_filtres: 6,
  limite_max: 500,
  dictionnaire: {
    valeurs: { ville: ["Valbrune", "Port-Ondine"], classe: ["C", "F"] },
    dates: {},
    nb_diagnostics: 8,
    tronque: [],
    genere_le: "2026-12-06T09:00:00",
  },
  exemples: ["Combien de diagnostics sont enregistrés ?"],
};

type Handler = Parameters<typeof mockFetch>[0];

const LECTRICE = { ...ANONYME, login: "lea", nom: "Léa Lecture", authentifie: true };

function serveur(
  extra: Handler = () => ({ status: 404, body: { detail: "inconnu" } }),
  moi: typeof ANONYME = LECTRICE,
) {
  return mockFetch((url, init) => {
    if (url.pathname === "/api/moi") return { body: moi };
    if (url.pathname === "/api/requetes/historique") return { body: HISTORIQUE };
    if (url.pathname === "/api/requetes/schema") return { body: SCHEMA };
    return extra(url, init);
  });
}

/** JSON body of the last POST to `path`. */
function envoi(fetchMock: ReturnType<typeof mockFetch>, path: string): unknown {
  const appels = fetchMock.mock.calls.filter(([input]) => String(input).startsWith(path));
  const dernier = appels.at(-1);
  return dernier ? JSON.parse(String(dernier[1]?.body)) : undefined;
}

async function poser(question: string) {
  fireEvent.change(await screen.findByLabelText("Votre question"), {
    target: { value: question },
  });
  fireEvent.click(screen.getByRole("button", { name: "Poser la question" }));
}

describe("QuestionsPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("répond : reformulation, complétude, tableau, SQL en repli", async () => {
    const fetchMock = serveur((url) =>
      url.pathname === "/api/requetes/question" ? { body: reponse() } : { status: 404, body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");

    const zone = await screen.findByRole("region", { name: "Réponse" });
    expect(within(zone).getByText("Diagnostics à Valbrune.")).toBeInTheDocument();
    expect(within(zone).getByText(/1 ligne\(s\) ont des champs vides \(Lot\)/)).toHaveTextContent(
      "un champ vide signifie « non renseigné dans le rapport », pas « absent »",
    );
    const lignes = within(zone).getAllByRole("row");
    expect(lignes).toHaveLength(3); // header + 2
    expect(within(lignes[0] as HTMLElement).getByText("Encore valide")).toBeInTheDocument();
    expect(lignes[1]).toHaveTextContent("oui");
    expect(lignes[2]).toHaveTextContent("non");
    expect(within(lignes[2] as HTMLElement).getByTitle("Non renseigné dans le rapport")).toBeInTheDocument();
    expect(within(lignes[1] as HTMLElement).getByRole("link", { name: "31" })).toHaveAttribute(
      "href",
      "/rapports/31",
    );
    // The SQL is there for the curious, folded.
    expect(within(zone).getByText("SQL exécuté").closest("details")).not.toHaveAttribute("open");
    expect(envoi(fetchMock, "/api/requetes/question")).toEqual({
      question: "diagnostics à Valbrune",
      variantes_retenues: null,
    });
  });

  it("explique un refus du garde-fou et montre le SQL proposé", async () => {
    serveur(() => ({
      status: 400,
      body: {
        detail: "Requête refusée par le garde-fou : seules les lectures sont permises.",
        motif: "Requête refusée par le garde-fou : seules les lectures sont permises.",
        sql: "DELETE FROM rapports",
        reformulation: null,
        source: "mock",
      },
    }));
    renderApp("/questions");
    await poser("tout effacer");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Requête refusée. Requête refusée par le garde-fou : seules les lectures sont permises.",
    );
    expect(screen.getByText("SQL proposé")).toBeInTheDocument();
    expect(screen.getByText("DELETE FROM rapports")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Exporter en CSV" })).not.toBeInTheDocument();
  });

  it("propose d'autres écritures et relance avec le choix fait", async () => {
    const avecVariantes = reponse({
      variantes: [
        { colonne: "ville", ecrit: "Valbrune", valeur: "VALBRUNE", nb_lignes: 2, incluse_par_defaut: true },
        { colonne: "ville", ecrit: "Valbrune", valeur: "Val-Brune", nb_lignes: 1, incluse_par_defaut: true },
      ],
    });
    const fetchMock = serveur((url) =>
      url.pathname === "/api/requetes/question" ? { body: avecVariantes } : { status: 404, body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");

    const groupe = await screen.findByRole("group", { name: /D'autres écritures existent/ });
    fireEvent.click(within(groupe).getByRole("checkbox", { name: /Val-Brune/ }));
    fireEvent.click(within(groupe).getByRole("button", { name: "Relancer avec ce choix" }));

    await waitFor(() =>
      expect(envoi(fetchMock, "/api/requetes/question")).toEqual({
        question: "diagnostics à Valbrune",
        variantes_retenues: [{ colonne: "ville", valeur: "VALBRUNE" }],
      }),
    );
  });

  it("aucun résultat : les valeurs proches remplissent la question", async () => {
    const vide = reponse({
      lignes: [],
      nb_lignes: 0,
      completude: { nb_lignes_incompletes: 0, colonnes_avec_vides: [], detail_colonnes: [] },
      question: "diagnostics à Valbrun",
      valeurs_proches: [{ colonne: "ville", valeur: "Valbrun", proches: ["Valbrune"] }],
    });
    serveur(() => ({ body: vide }));
    renderApp("/questions");
    await poser("diagnostics à Valbrun");

    expect(await screen.findByText(/Aucun champ vide/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Valbrune" }));
    expect(screen.getByLabelText("Votre question")).toHaveValue("diagnostics à Valbrune");
  });

  it("mode expert : envoie les filtres tels que saisis, sans IA", async () => {
    const fetchMock = serveur((url) =>
      url.pathname === "/api/requetes/expert"
        ? { body: reponse({ source: "expert", reformulation: "Mode expert : filtres appliqués tels que saisis (sans IA)." }) }
        : { status: 404, body: {} },
    );
    renderApp("/questions");
    fireEvent.click(screen.getByText("Mode expert : filtres sans IA"));

    fireEvent.change(await screen.findByRole("combobox", { name: "Colonne 1" }), {
      target: { value: "classe" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Opérateur 1" }), {
      target: { value: "parmi" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Valeur 1" }), {
      target: { value: "F ; G" },
    });
    expect(screen.getByText("classe énergie DPE (A à G)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Ajouter un filtre" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Colonne 2" }), {
      target: { value: "lot" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Opérateur 2" }), {
      target: { value: "est_vide" },
    });
    expect(screen.queryByRole("textbox", { name: "Valeur 2" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Filtrer" }));
    expect(await screen.findByText(/Mode expert : filtres appliqués/)).toBeInTheDocument();
    expect(envoi(fetchMock, "/api/requetes/expert")).toEqual({
      filtres: [
        { colonne: "classe", operateur: "parmi", valeur: ["F", "G"] },
        { colonne: "lot", operateur: "est_vide" },
      ],
    });
  });

  it("libellés français du serveur, opérateurs en clair, 6 filtres au plus", async () => {
    serveur(() => ({ status: 404, body: {} }));
    renderApp("/questions");
    fireEvent.click(screen.getByText("Mode expert : filtres sans IA"));

    const colonne = await screen.findByRole("combobox", { name: "Colonne 1" });
    const options = within(colonne).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["— choisir —", "Ville", "Classe énergie", "Encore valide", "Lot"]);
    const operateurs = within(screen.getByRole("combobox", { name: "Opérateur 1" }))
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(operateurs).toEqual(["est égal à", "est différent de", "est parmi (séparer par ;)", "est vide"]);

    for (let i = 0; i < 5; i++) {
      fireEvent.click(screen.getByRole("button", { name: "Ajouter un filtre" }));
    }
    expect(screen.getByRole("combobox", { name: "Colonne 6" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ajouter un filtre" })).not.toBeInTheDocument();
  });

  it("aucun nom technique dans les en-têtes du tableau", async () => {
    serveur((url) =>
      url.pathname === "/api/requetes/question" ? { body: reponse() } : { status: 404, body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");
    const zone = await screen.findByRole("region", { name: "Réponse" });
    const entetes = within(zone).getAllByRole("columnheader").map((th) => th.textContent);
    expect(entetes).toEqual([
      "N° du diagnostic",
      "Ville",
      "Lot",
      "Classe énergie",
      "Encore valide",
      "N° du rapport",
    ]);
  });

  it("historique : rejoue le SQL d'une requête acceptée, pas d'une refusée", async () => {
    const fetchMock = serveur((url) =>
      url.pathname === "/api/requetes/4/rejouer"
        ? { body: reponse({ source: "rejeu", reformulation: "Rejeu du SQL conservé de la requête n° 4" }) }
        : { status: 404, body: {} },
    );
    renderApp("/questions");

    const historique = await screen.findByRole("complementary", { name: "Historique" });
    expect(await within(historique).findByText(/· refusée/)).toBeInTheDocument();
    expect(within(historique).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(within(historique).getByRole("button", { name: /requête n° 4/ }));

    expect(await screen.findByText("Rejeu du SQL conservé de la requête n° 4")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input) === "/api/requetes/4/rejouer")).toBe(
      true,
    );
  });

  it("exporte en CSV le résultat affiché (SQL conservé de la requête)", async () => {
    const creer = vi.fn<(obj: Blob | MediaSource) => string>(() => "blob:fictif");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: creer, revokeObjectURL: vi.fn<(url: string) => void>() }));
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const fetchMock = serveur((url) =>
      url.pathname === "/api/requetes/question" ? { body: reponse() } : { body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");

    fireEvent.click(await screen.findByRole("button", { name: "Exporter en CSV" }));
    await waitFor(() => expect(clic).toHaveBeenCalled());
    expect(creer).toHaveBeenCalled();
    const appel = fetchMock.mock.calls.find(([input]) => String(input).includes("/export"));
    expect(String(appel?.[0])).toBe("/api/requetes/export?format=csv");
    expect(JSON.parse(String(appel?.[1]?.body))).toEqual({ requete_id: 5 });
  });

  it("visiteur : pas d'historique, export depuis la question elle-même", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn<(obj: Blob | MediaSource) => string>(() => "blob:fictif"), revokeObjectURL: vi.fn<(url: string) => void>() }));
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const fetchMock = serveur(
      (url) =>
        url.pathname === "/api/requetes/question"
          ? { body: reponse({ requete_id: null }) }
          : { body: {} },
      ANONYME,
    );
    renderApp("/questions");

    const historique = await screen.findByRole("complementary", { name: "Historique" });
    expect(
      await within(historique).findByText(/pour garder l'historique de vos questions/),
    ).toBeInTheDocument();
    expect(within(historique).getByRole("link", { name: "Connectez-vous" })).toHaveAttribute(
      "href",
      "/connexion",
    );
    expect(
      fetchMock.mock.calls.some(([input]) => String(input).includes("/api/requetes/historique")),
    ).toBe(false);

    await poser("diagnostics à Valbrune");
    fireEvent.click(await screen.findByRole("button", { name: "Exporter en CSV" }));
    await waitFor(() => expect(clic).toHaveBeenCalled());
    expect(envoi(fetchMock, "/api/requetes/export")).toEqual({
      question: "diagnostics à Valbrune",
      variantes_retenues: null,
    });
  });

  it("visiteur, mode expert : l'export renvoie les filtres", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn<(obj: Blob | MediaSource) => string>(() => "blob:fictif"), revokeObjectURL: vi.fn<(url: string) => void>() }));
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const fetchMock = serveur(
      (url) =>
        url.pathname === "/api/requetes/expert"
          ? { body: reponse({ requete_id: null, source: "expert" }) }
          : { body: {} },
      ANONYME,
    );
    renderApp("/questions");
    fireEvent.click(screen.getByText("Mode expert : filtres sans IA"));
    fireEvent.change(await screen.findByRole("combobox", { name: "Colonne 1" }), {
      target: { value: "classe" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Opérateur 1" }), {
      target: { value: "parmi" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Valeur 1" }), {
      target: { value: "F ; G" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filtrer" }));
    fireEvent.click(await screen.findByRole("button", { name: "Exporter en CSV" }));
    await waitFor(() => expect(clic).toHaveBeenCalled());
    expect(envoi(fetchMock, "/api/requetes/export")).toEqual({
      filtres: [{ colonne: "classe", operateur: "parmi", valeur: ["F", "G"] }],
    });
  });

  it("détaille la complétude par colonne, repliée sous le résumé", async () => {
    serveur((url) =>
      url.pathname === "/api/requetes/question"
        ? { body: reponse() }
        : { status: 404, body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");
    const detail = (await screen.findByText("Détail par colonne")).closest(
      "details",
    );
    expect(detail).not.toHaveAttribute("open");
    expect(
      within(detail as HTMLElement).getByText(
        /Lot : vide sur 1 ligne\(s\) sur 2 \(50 %\)/i,
      ),
    ).toBeInTheDocument();
  });

  it("pas de détail quand aucun champ n'est vide", async () => {
    serveur((url) =>
      url.pathname === "/api/requetes/question"
        ? {
            body: reponse({
              completude: {
                nb_lignes_incompletes: 0,
                colonnes_avec_vides: [],
                detail_colonnes: [],
              },
            }),
          }
        : { status: 404, body: {} },
    );
    renderApp("/questions");
    await poser("diagnostics à Valbrune");
    await screen.findByText("Aucun champ vide.", { exact: false });
    expect(screen.queryByText("Détail par colonne")).not.toBeInTheDocument();
  });
});

describe("Suggestions pendant la frappe", () => {
  const SUGGESTIONS = {
    suggestions: [
      {
        type: "valeur",
        texte: "Valbrune",
        colonne: "ville",
        remplacement: "diagnostics à Valbrune",
      },
      {
        type: "question",
        texte: "Quels DPE à Valbrune ?",
        colonne: null,
        remplacement: "Quels DPE à Valbrune ?",
      },
    ],
  };
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  function avecSuggestions() {
    return serveur((url) =>
      url.pathname === "/api/requetes/suggestions"
        ? {
            body:
              url.searchParams.get("q")!.length >= 2
                ? SUGGESTIONS
                : { suggestions: [] },
          }
        : { status: 404, body: {} },
    );
  }
  const appelsSuggestions = (m: ReturnType<typeof mockFetch>) =>
    m.mock.calls.filter(([i]) => String(i).includes("/suggestions"));

  it("attend une pause dans la frappe avant d'interroger le serveur", async () => {
    const fetchMock = avecSuggestions();
    renderApp("/questions");
    const champ = await screen.findByLabelText("Votre question");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    for (const t of ["di", "dia", "diag", "diagn"])
      fireEvent.change(champ, { target: { value: t } });
    expect(appelsSuggestions(fetchMock)).toHaveLength(0);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(200);
    });
    await waitFor(() => expect(appelsSuggestions(fetchMock)).toHaveLength(1));
    expect(String(appelsSuggestions(fetchMock)[0]?.[0])).toContain("q=diagn");
  });

  it("n'interroge pas sous 2 lettres", async () => {
    const fetchMock = avecSuggestions();
    renderApp("/questions");
    const champ = await screen.findByLabelText("Votre question");
    fireEvent.change(champ, { target: { value: "d" } });
    await new Promise((r) => setTimeout(r, 300));
    expect(appelsSuggestions(fetchMock)).toHaveLength(0);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("se choisit au clavier : flèche bas puis Entrée remplace le champ", async () => {
    avecSuggestions();
    renderApp("/questions");
    const champ = await screen.findByLabelText("Votre question");
    fireEvent.change(champ, { target: { value: "diagnostics à Valb" } });
    expect(await screen.findByRole("listbox")).toBeInTheDocument();
    expect(champ).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(champ, { key: "ArrowDown" });
    // Inside the list: the domain selector of the header has options too.
    expect(within(screen.getByRole("listbox")).getAllByRole("option")[0]).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(champ).toHaveAttribute("aria-activedescendant", "suggestion-0");
    fireEvent.keyDown(champ, { key: "Enter" });
    expect(champ).toHaveValue("diagnostics à Valbrune");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("se choisit à la souris, et Échap ferme la liste", async () => {
    avecSuggestions();
    renderApp("/questions");
    const champ = await screen.findByLabelText("Votre question");
    fireEvent.change(champ, { target: { value: "dpe Valb" } });
    await screen.findByRole("listbox");
    fireEvent.keyDown(champ, { key: "Escape" });
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    fireEvent.change(champ, { target: { value: "dpe Valbr" } });
    fireEvent.mouseDown(
      await screen.findByRole("option", { name: /Quels DPE à Valbrune/ }),
    );
    expect(champ).toHaveValue("Quels DPE à Valbrune ?");
  });
});
