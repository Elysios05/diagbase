import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RELECTEUR, resume } from "../fixtures";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const CLE = "diagbase.domaine";

/** Reports of both domains; the list answered depends on `?domaine=`. */
const RAPPORTS = [
  resume(1, { fichier: "dpe_valbrune.pdf", type: "DPE", domaine: "immobilier" }),
  resume(2, { fichier: "facture_f001.pdf", type: "FACTURE", domaine: "factures" }),
];

function serveur(moi: unknown = ANONYME) {
  return mockFetch((url) => {
    if (url.pathname === "/api/moi") return { body: moi };
    if (url.pathname === "/api/rapports") {
      const domaine = url.searchParams.get("domaine");
      const rapports = RAPPORTS.filter((r) => !domaine || r.domaine === domaine);
      return { body: { compteurs: { REVIEW_REQUIRED: rapports.length }, rapports } };
    }
    if (url.pathname === "/api/requetes/schema") {
      return { body: { exemples: ["Quels avoirs ont été reçus ?"] } };
    }
    if (url.pathname === "/api/requetes/question") {
      return { status: 400, body: { detail: "refusée", motif: "refusée" } };
    }
    return { status: 404, body: { detail: "inconnu" } };
  });
}

/** Paths and `domaine` of the GET calls made so far (POST bodies are checked apart). */
function demandes(fetchMock: ReturnType<typeof mockFetch>, chemin: string): (string | null)[] {
  return fetchMock.mock.calls
    .map(([input]) => new URL(String(input), "http://localhost"))
    .filter((url) => url.pathname === chemin)
    .map((url) => url.searchParams.get("domaine"));
}

const selecteur = () => screen.findByRole("combobox", { name: "Domaine" });

describe("Sélecteur de domaine", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("propose Tous et les domaines de l'API, et filtre la liste en le mémorisant", async () => {
    const fetchMock = serveur();
    renderApp("/suivi");
    const choix = await selecteur();
    expect(within(choix).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Tous",
      "Diagnostics immobiliers",
      "Factures fournisseurs",
      "Baux de location",
      "Contrôles techniques automobiles",
    ]);
    expect(choix).toHaveValue("");
    // « Tous »: the request of before, without domain.
    expect(await screen.findByText("facture_f001.pdf")).toBeInTheDocument();
    expect(demandes(fetchMock, "/api/rapports")).toEqual([null]);

    fireEvent.change(choix, { target: { value: "factures" } });
    await waitFor(() => expect(screen.queryByText("dpe_valbrune.pdf")).not.toBeInTheDocument());
    expect(await screen.findByText("facture_f001.pdf")).toBeInTheDocument();
    expect(demandes(fetchMock, "/api/rapports")).toContain("factures");
    expect(window.localStorage.getItem(CLE)).toBe("factures");
    // The type label comes from the API (« Facture », not the code).
    const ligne = screen.getByText("facture_f001.pdf").closest("tr") as HTMLElement;
    expect(within(ligne).getByText("Facture")).toBeInTheDocument();

    fireEvent.change(choix, { target: { value: "" } });
    expect(await screen.findByText("dpe_valbrune.pdf")).toBeInTheDocument();
    expect(window.localStorage.getItem(CLE)).toBeNull();
  });

  it("reprend le domaine mémorisé dans ce navigateur", async () => {
    window.localStorage.setItem(CLE, "factures");
    const fetchMock = serveur();
    renderApp("/suivi");
    expect(await selecteur()).toHaveValue("factures");
    expect(await screen.findByText("facture_f001.pdf")).toBeInTheDocument();
    expect(demandes(fetchMock, "/api/rapports")[0]).toBe("factures");
  });

  it("un domaine mémorisé que le serveur ne connaît plus vaut « Tous »", async () => {
    window.localStorage.setItem(CLE, "jardinage");
    const fetchMock = serveur();
    renderApp("/suivi");
    expect(await selecteur()).toHaveValue("");
    expect(await screen.findByText("dpe_valbrune.pdf")).toBeInTheDocument();
    await waitFor(() => expect(demandes(fetchMock, "/api/rapports")).toContain(null));
  });

  it("fonctionne sans localStorage (navigation privée, stockage bloqué)", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("bloqué");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("bloqué");
    });
    serveur();
    renderApp("/suivi");
    const choix = await selecteur();
    expect(choix).toHaveValue("");
    fireEvent.change(choix, { target: { value: "factures" } });
    await waitFor(() => expect(screen.queryByText("dpe_valbrune.pdf")).not.toBeInTheDocument());
    expect(choix).toHaveValue("factures");
  });

  it("questions d'un autre domaine : ses exemples, pas de mode expert, domaine envoyé", async () => {
    window.localStorage.setItem(CLE, "factures");
    const fetchMock = serveur(RELECTEUR);
    renderApp("/questions");
    const exemple = await screen.findByRole("button", { name: "Quels avoirs ont été reçus ?" });
    expect(screen.queryByText("Mode expert : filtres sans IA")).not.toBeInTheDocument();
    expect(demandes(fetchMock, "/api/requetes/schema")).toEqual(["factures"]);
    fireEvent.click(exemple);
    fireEvent.click(screen.getByRole("button", { name: "Poser la question" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([input]) =>
        String(input).includes("/api/requetes/question"),
      );
      expect(JSON.parse(String(post?.[1]?.body))).toEqual({
        question: "Quels avoirs ont été reçus ?",
        variantes_retenues: null,
        domaine: "factures",
      });
    });
    // The history is read again after the question: always the chosen domain's.
    const historiques = demandes(fetchMock, "/api/requetes/historique");
    expect(historiques.length).toBeGreaterThan(0);
    expect(historiques.every((d) => d === "factures")).toBe(true);
  });

  it("le dépôt détecte le domaine par défaut, ou envoie celui choisi", async () => {
    const fetchMock = mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/limites-depot") {
        return {
          body: {
            formats: ["PDF"],
            accept: ".pdf",
            taille_max_mo: 50,
            dossier_surveille: "inbox",
            taille_max_archive_mo: 200,
            max_documents: 200,
          },
        };
      }
      if (init?.method === "POST") return { body: { resultats: [] } };
      return { status: 404, body: { detail: "inconnu" } };
    });
    renderApp("/depot");
    const choix = await screen.findByLabelText("Domaine des documents");
    expect(choix).toHaveValue("");
    expect(within(choix).getAllByRole("option")[0]).toHaveTextContent("Détection automatique");

    const envoyer = async (nom: string) => {
      const input = screen.getByLabelText("Choisir des fichiers");
      fireEvent.change(input, { target: { files: [new File(["%PDF"], nom)] } });
      fireEvent.click(await screen.findByRole("button", { name: "Déposer le fichier" }));
      await screen.findByRole("status");
    };
    await envoyer("auto.pdf");
    fireEvent.change(choix, { target: { value: "baux" } });
    await envoyer("bail.pdf");
    const formulaires = fetchMock.mock.calls
      .filter(([, init]) => init?.method === "POST")
      .map(([, init]) => init?.body as FormData);
    expect(formulaires.map((f) => f.get("domaine"))).toEqual([null, "baux"]);
  });
});
