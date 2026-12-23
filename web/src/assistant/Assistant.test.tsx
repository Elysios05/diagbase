// Assistant (issue #156): route and reason, sources (file, type, page, highlighted words, link
// to the passage), route change, written answer with clickable citations, SQL answer, help
// panel, and the conversation kept on the page. Combined answer (#220): numbered table, written
// answer citing table lines and passages, passage opened framed on its page.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ReponseAssistant, ReponseRequete, SourceAssistant } from "../api/client";
import { ANONYME, mockFetch, renderApp } from "../test-utils";
import { surligner } from "./Assistant";

function source(over: Partial<SourceAssistant> = {}): SourceAssistant {
  return {
    numero: 1,
    type: "passage",
    titre: "Rapport n° 7, page 2",
    extrait: "Absence d'indices d'infestation de termites dans les parties visitées.",
    surlignes: [
      [20, 31],
      [35, 43],
    ],
    lien: "/rapports/7?page=2&passage=45",
    rapport_id: 7,
    page: 2,
    passage_id: 45,
    zones: [],
    fichier: "termites_0007.pdf",
    type_diagnostic: "TERMITES",
    lignes: [],
    ...over,
  };
}

function reponse(over: Partial<ReponseAssistant> = {}): ReponseAssistant {
  return {
    question: "Y a-t-il des termites ?",
    route: "documents",
    raison: "la question demande ce que disent les documents",
    mode: "extraits",
    trouve: true,
    message: "Voici les passages des documents les plus proches de votre question.",
    sources: [source()],
    phrases: [],
    phrases_retirees: 0,
    requete: null,
    refus: null,
    ...over,
  };
}

const REQUETE: ReponseRequete = {
  ok: true,
  sql: "SELECT COUNT(*) AS nombre FROM v_diagnostics_complets WHERE classe IN ('F', 'G')",
  reformulation: "Nombre de DPE classés F ou G.",
  source: "mock",
  colonnes: ["nombre"],
  libelles: { nombre: "Nombre" },
  lignes: [[12]],
  nb_lignes: 1,
  tronque: false,
  completude: { nb_lignes_incompletes: 0, colonnes_avec_vides: [], detail_colonnes: [] },
  question: "Combien de DPE F ou G ?",
  variantes: [],
  variantes_appliquees: [],
  valeurs_proches: [],
  dictionnaire_genere_le: null,
  requete_id: 9,
  execute_le: null,
};

/** The server: "who am I", then the assistant answers with `reponses` in turn. */
function serveur(...reponses: (ReponseAssistant | { status: number; body: unknown })[]) {
  let n = 0;
  return mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: ANONYME };
    if (url.pathname === "/api/assistant") {
      const r = reponses[Math.min(n++, reponses.length - 1)];
      return r && "status" in r ? r : { body: r };
    }
    return { body: { compteurs: {}, rapports: [] } };
  });
}

function demander(question: string) {
  fireEvent.change(screen.getByLabelText("Votre question"), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Demander" }));
}

function corps(fetchMock: ReturnType<typeof mockFetch>, index: number): unknown {
  const appels = fetchMock.mock.calls.filter(([u]) => String(u) === "/api/assistant");
  return JSON.parse(String(appels[index]?.[1]?.body));
}

describe("Assistant", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("documents : route expliquée, source avec fichier, type, page, mots surlignés et lien", async () => {
    const fetchMock = serveur(reponse());
    renderApp("/assistant");
    demander("Y a-t-il des termites ?");

    expect(
      await screen.findByText(
        "J'ai cherché dans les documents (la question demande ce que disent les documents).",
      ),
    ).toBeInTheDocument();
    expect(corps(fetchMock, 0)).toEqual({ question: "Y a-t-il des termites ?", route: null });
    const src = within(screen.getByRole("list", { name: "Sources" })).getByRole("listitem");
    expect(src).toHaveTextContent("[1] termites_0007.pdf · Termites · page 2");
    const marques = src.querySelectorAll("mark");
    expect([...marques].map((m) => m.textContent)).toEqual(["infestation", "termites"]);
    expect(within(src).getByRole("link", { name: "Ouvrir le rapport n° 7, page 2" })).toHaveAttribute(
      "href",
      "/rapports/7?page=2&passage=45",
    );
    // The question stays in the conversation; the box is emptied for the next one.
    expect(screen.getByText("Y a-t-il des termites ?")).toBeInTheDocument();
    expect(screen.getByLabelText("Votre question")).toHaveValue("");
  });

  it("le lien d'un rapport à revoir ouvre la revue (relecteur)", async () => {
    serveur(reponse({ sources: [source({ lien: "/revue/7?page=2&passage=45" })] }));
    renderApp("/assistant");
    demander("termites ?");
    expect(
      await screen.findByRole("link", { name: "Ouvrir dans la revue, page 2" }),
    ).toHaveAttribute("href", "/revue/7?page=2&passage=45");
  });

  it("changer de route repose la même question à cet endroit", async () => {
    const fetchMock = serveur(
      reponse(),
      reponse({
        route: "aide",
        raison: "route choisie par l'utilisateur",
        message: "Voici les sections du guide utilisateur les plus proches de votre question.",
        sources: [
          source({
            type: "guide",
            titre: "Interroger la base en français › Exporter",
            extrait: "Le bouton Exporter enregistre le tableau en CSV ou en Excel.",
            surlignes: [[10, 18]],
            lien: "/aide#exporter",
            rapport_id: null,
            page: null,
            passage_id: null,
            fichier: null,
            type_diagnostic: null,
          }),
        ],
      }),
    );
    renderApp("/assistant");
    demander("Y a-t-il des termites ?");
    const documents = await screen.findByRole("button", { name: "Documents" });
    expect(documents).toHaveAttribute("aria-pressed", "true");
    expect(documents).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Aide" }));
    expect(await screen.findByText(/J'ai cherché dans le guide utilisateur/)).toBeInTheDocument();
    expect(corps(fetchMock, 1)).toEqual({ question: "Y a-t-il des termites ?", route: "aide" });
    expect(screen.getByRole("link", { name: "Lire cette section du guide" })).toHaveAttribute(
      "href",
      "/aide#exporter",
    );
    expect(screen.getByText("Interroger la base en français › Exporter")).toBeInTheDocument();
    // Both answers stay on the page.
    expect(screen.getAllByText("Y a-t-il des termites ?")).toHaveLength(2);
  });

  it("réponse rédigée : chaque phrase suivie de numéros de source cliquables", async () => {
    serveur(
      reponse({
        mode: "redige",
        message: "Aucun indice de termites n'a été relevé.",
        phrases: [
          { texte: "Aucun indice de termites n'a été relevé.", citations: [1, 2], lignes: [] },
        ],
        phrases_retirees: 1,
        sources: [source(), source({ numero: 2, fichier: "termites_0008.pdf", passage_id: 46 })],
      }),
    );
    renderApp("/assistant");
    demander("termites ?");
    const phrase = await screen.findByText(/Aucun indice de termites/);
    fireEvent.click(within(phrase).getByRole("button", { name: "Voir la source 2" }));
    const sources = within(screen.getByRole("list", { name: "Sources" })).getAllByRole("listitem");
    expect(sources[1]).toHaveFocus();
    expect(sources[1]).toHaveTextContent("termites_0008.pdf");
    expect(screen.getByText("1 phrase(s) sans source ont été retirées de la réponse.")).toBeInTheDocument();
  });

  it("chiffres : le tableau et le SQL comme sur Questions, lien « Ouvrir dans Questions »", async () => {
    serveur(
      reponse({
        route: "sql",
        mode: "sql",
        raison: "la question demande un nombre ou une liste",
        message: "Nombre de DPE classés F ou G.",
        sources: [],
        question: "Combien de DPE F ou G ?",
        requete: REQUETE,
      }),
    );
    renderApp("/assistant");
    demander("Combien de DPE F ou G ?");
    expect(await screen.findByText("Nombre de DPE classés F ou G.")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Nombre" })).toBeInTheDocument();
    expect(screen.getByText(/SELECT COUNT/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ouvrir dans Questions" })).toHaveAttribute(
      "href",
      "/questions?q=Combien+de+DPE+F+ou+G+%3F&requete=9",
    );
  });

  it("chiffres + documents : tableau numéroté, réponse qui cite lignes et passages", async () => {
    const tableau: ReponseRequete = {
      ...REQUETE,
      sql: "SELECT diagnostic_id, ville, classe FROM v_diagnostics_complets WHERE classe = 'G'",
      reformulation: "J'ai compris : Diagnostics — DPE, de classe énergie G, à Valbrune.",
      colonnes: ["diagnostic_id", "ville", "classe"],
      libelles: { diagnostic_id: "N°", ville: "Ville", classe: "Classe" },
      lignes: [
        [3, "Valbrune", "G"],
        [5, "Valbrune", "G"],
      ],
      nb_lignes: 2,
    };
    serveur(
      reponse({
        route: "combinee",
        mode: "redige",
        raison: "la question demande à la fois une sélection chiffrée et le contenu des documents",
        message: "Deux DPE sont classés G. Il faut isoler les combles.",
        phrases: [
          { texte: "Deux DPE sont classés G.", citations: [], lignes: [1, 2] },
          { texte: "Il faut isoler les combles.", citations: [1], lignes: [] },
        ],
        sources: [
          source({
            extrait: "Recommandations : isoler les combles perdus.",
            surlignes: [[0, 15]],
            lignes: [2],
            zones: [
              {
                page: 2,
                x0: 59.5,
                top: 84.2,
                x1: 297.5,
                bottom: 168.4,
                largeur_page: 595,
                hauteur_page: 842,
              },
            ],
          }),
        ],
        requete: tableau,
        nb_documents: 2,
      }),
    );
    renderApp("/assistant");
    demander("Les DPE G à Valbrune : que disent leurs recommandations ?");
    expect(
      await screen.findByText(/J'ai cherché dans la base, puis le texte des documents retenus/),
    ).toBeInTheDocument();
    // The table, lines numbered; [L2] brings line 2 into view.
    expect(screen.getByRole("columnheader", { name: "Ligne" })).toBeInTheDocument();
    const phrase = screen.getByText(/Deux DPE sont classés G/);
    fireEvent.click(within(phrase).getByRole("button", { name: "Voir la ligne 2 du tableau" }));
    const ligne2 = screen.getByRole("cell", { name: "L2" }).closest("tr");
    expect(ligne2).toHaveFocus();
    expect(screen.getByText("Passages cherchés uniquement dans les 2 documents retenus par la requête.")).toBeInTheDocument();
    // The source says which line it comes from, and opens framed on its page.
    const src = within(screen.getByRole("list", { name: "Sources" })).getByRole("listitem");
    expect(src).toHaveTextContent("Document de la ligne L2 du tableau");
    fireEvent.click(within(src).getByRole("button", { name: "Voir dans la page" }));
    expect(within(src).getByRole("img", { name: "Page 2 du rapport n° 7" })).toHaveAttribute(
      "src",
      "/api/rapports/7/pages/2",
    );
    const zone = within(src).getByTestId("zone-passage");
    expect(zone).toHaveStyle({ left: "10%", top: "10%", width: "40%", height: "10%" });
    expect(within(src).getByText("Passage encadré en pointillés, page 2.")).toBeInTheDocument();
    fireEvent.click(within(src).getByRole("button", { name: "Masquer la page" }));
    expect(within(src).queryByRole("img")).not.toBeInTheDocument();
  });

  it("chiffres + documents sans passage : le tableau et le message, sans source", async () => {
    serveur(
      reponse({
        route: "combinee",
        trouve: false,
        message: "Je ne trouve pas cette information dans le texte des 2 documents retenus.",
        sources: [],
        requete: { ...REQUETE, reformulation: "Nombre de DPE classés G." },
        nb_documents: 2,
      }),
    );
    renderApp("/assistant");
    demander("Combien de DPE G, et que disent-ils de la piscine ?");
    expect(
      await screen.findByText("Je ne trouve pas cette information dans le texte des 2 documents retenus."),
    ).toBeInTheDocument();
    expect(screen.getByText("Nombre de DPE classés G.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Sources" })).not.toBeInTheDocument();
    // The route can be chosen by hand too.
    expect(screen.getByRole("button", { name: "Chiffres + documents" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("chiffres refusés : le motif du garde-fou", async () => {
    serveur(
      reponse({
        route: "sql",
        mode: "sql",
        trouve: false,
        sources: [],
        message: "écriture interdite",
        refus: {
          detail: "écriture interdite",
          motif: "écriture interdite",
          sql: "DELETE FROM rapports",
          reformulation: null,
          source: "mock",
        },
      }),
    );
    renderApp("/assistant");
    demander("efface tout");
    expect(await screen.findByText("écriture interdite")).toBeInTheDocument();
    expect(screen.getByText("Requête refusée.")).toBeInTheDocument();
  });

  it("rien trouvé : le dit, sans source", async () => {
    serveur(
      reponse({
        trouve: false,
        sources: [],
        message: "Je ne trouve pas cette information dans les documents.",
      }),
    );
    renderApp("/assistant");
    demander("piscine ?");
    expect(
      await screen.findByText("Je ne trouve pas cette information dans les documents."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("erreur du serveur affichée dans la conversation", async () => {
    serveur({ status: 500, body: { detail: "Assistant indisponible." } });
    renderApp("/assistant");
    demander("termites ?");
    expect(await screen.findByRole("alert")).toHaveTextContent("Assistant indisponible.");
  });

  it("Entrée envoie la question, Maj+Entrée passe à la ligne", async () => {
    const fetchMock = serveur(reponse());
    renderApp("/assistant");
    const champ = screen.getByLabelText("Votre question");
    fireEvent.change(champ, { target: { value: "termites ?" } });
    fireEvent.keyDown(champ, { key: "Enter", shiftKey: true });
    expect(fetchMock.mock.calls.some(([u]) => String(u) === "/api/assistant")).toBe(false);
    fireEvent.keyDown(champ, { key: "Enter" });
    await waitFor(() => expect(corps(fetchMock, 0)).toEqual({ question: "termites ?", route: null }));
  });

  it("en bas du panneau d'aide, sur n'importe quel écran", async () => {
    serveur(reponse());
    renderApp("/suivi");
    fireEvent.click(await screen.findByRole("button", { name: "Aide sur cet écran" }));
    const panneau = screen.getByRole("complementary", { name: /^Aide/ });
    fireEvent.change(within(panneau).getByLabelText("Demandez à l'assistant"), {
      target: { value: "termites ?" },
    });
    fireEvent.click(within(panneau).getByRole("button", { name: "Demander" }));
    expect(await within(panneau).findByText("termites_0007.pdf")).toBeInTheDocument();
  });

  it("le menu principal mène à l'assistant", async () => {
    serveur(reponse());
    renderApp("/suivi");
    expect(await screen.findByRole("link", { name: "Assistant" })).toHaveAttribute(
      "href",
      "/assistant",
    );
  });
});

describe("surligner", () => {
  it("compte les caractères comme le serveur, même hors du plan de base", () => {
    // "🏠" is one character for Python, two UTF-16 units for JavaScript.
    const rendu = surligner("🏠 termites ici", [[2, 10]]);
    expect(rendu[0]).toBe("🏠 ");
    expect(rendu[2]).toBe(" ici");
  });

  it("ignore une zone vide ou qui chevauche la précédente", () => {
    const rendu = surligner("abcdef", [
      [3, 3],
      [0, 2],
      [1, 4],
    ]);
    expect(rendu).toHaveLength(2); // <mark>ab</mark> + "cdef"
    expect(rendu[1]).toBe("cdef");
  });

  it("le texte n'est jamais interprété comme du HTML", async () => {
    serveur(reponse({ sources: [source({ extrait: "<img src=x onerror=alert(1)>", surlignes: [] })] }));
    renderApp("/assistant");
    demander("termites ?");
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img[src=x]")).toBeNull();
  });
});
