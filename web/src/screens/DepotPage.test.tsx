// Deposit screen: choose or drop files, one request per file, the server's answer per file.
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LimitesDepot, ResultatDepot } from "../api/client";
import { RELECTEUR } from "../fixtures";
import { ANONYME, mockFetch, renderApp } from "../test-utils";

const LIMITES: LimitesDepot = {
  formats: ["PDF", "Word (.docx)"],
  accept: "application/pdf,.pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,.docx",
  taille_max_mo: 50,
  dossier_surveille: "var/inbox",
  taille_max_archive_mo: 200,
  max_documents: 200,
};

/** A single file: one report, no bundle. */
function unSeul(id: number) {
  return {
    nb_rapports: 1,
    rapport_ids: [id],
    rapports: [{ id, type: null, page_debut: null, page_fin: null }],
    liasse_id: null,
  };
}

/** A refused file: no report. */
const aucun = { nb_rapports: 0, rapport_ids: [], rapports: [], liasse_id: null };

/** Synthetic answers of the server, by file name. */
const REPONSES: Record<string, ResultatDepot> = {
  "nouveau.pdf": {
    fichier: "nouveau.pdf",
    action: "cree",
    rapport_id: 41,
    ...unSeul(41),
    message: "« nouveau.pdf » déposé (rapport n° 41).",
  },
  "copie.pdf": {
    fichier: "copie.pdf",
    action: "doublon",
    rapport_id: 7,
    ...unSeul(7),
    message: "« copie.pdf » est déjà traité (rapport n° 7) : ignoré.",
  },
  "v2.pdf": {
    fichier: "v2.pdf",
    action: "remplace",
    rapport_id: 9,
    ...unSeul(9),
    message: "« v2.pdf » était en revue : remplacé et relancé.",
  },
  "liasse.pdf": {
    fichier: "liasse.pdf",
    action: "cree",
    rapport_id: 50,
    message:
      "« liasse.pdf » découpé en 3 diagnostics (liasse n° 4, rapports n° 50, 51, 52) : 3 créé(s).",
    nb_rapports: 3,
    rapport_ids: [50, 51, 52],
    rapports: [
      { id: 50, type: null, page_debut: 1, page_fin: 4 },
      { id: 51, type: "AMIANTE", page_debut: 5, page_fin: 5 },
      { id: 52, type: null, page_debut: null, page_fin: null },
    ],
    liasse_id: 4,
  },
  "notes.txt": {
    fichier: "notes.txt",
    action: "refuse",
    rapport_id: null,
    ...aucun,
    message: "« notes.txt » n'est pas un PDF",
  },
};

/** A .zip archive: one result per document found in it. */
const ARCHIVE: ResultatDepot[] = [
  {
    fichier: "lot.zip › dossier/a.pdf",
    action: "cree",
    rapport_id: 60,
    message: "« a.pdf » déposé",
    ...unSeul(60),
  },
  {
    fichier: "lot.zip › ../piege.pdf",
    action: "refuse",
    rapport_id: null,
    message: "« lot.zip › ../piege.pdf » : chemin refusé dans l'archive",
    ...aucun,
  },
];

function pdf(nom: string): File {
  return new File(["%PDF-1.4 fictif"], nom, { type: "application/pdf" });
}

/** Name of the single file sent in a POST /api/rapports. */
function nomEnvoye(init?: RequestInit): string {
  const form = init?.body as FormData;
  const fichier = form.get("fichiers") as File;
  return fichier.name;
}

function serveur(moi: unknown = RELECTEUR) {
  return mockFetch((url, init) => {
    if (url.pathname === "/api/moi") return { body: moi };
    if (url.pathname === "/api/rapports/limites-depot") return { body: LIMITES };
    if (url.pathname === "/api/rapports" && init?.method === "POST") {
      const nom = nomEnvoye(init);
      if (nom === "panne.pdf") return { status: 500, body: { detail: "Erreur interne." } };
      if (nom === "lot.zip") return { body: { resultats: ARCHIVE } };
      return { body: { resultats: [REPONSES[nom]] } };
    }
    return { status: 404, body: { detail: "inconnu" } };
  });
}

async function choisir(...fichiers: File[]) {
  const input = await screen.findByLabelText("Choisir des fichiers");
  fireEvent.change(input, { target: { files: fichiers } });
}

describe("DepotPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("annonce les limites du serveur et le dossier surveillé", async () => {
    serveur();
    renderApp("/depot");

    expect(await screen.findByText(/Formats acceptés : PDF, Word \(\.docx\) · 50 Mo au plus/)).toBeInTheDocument();
    expect(screen.getByText("var/inbox")).toBeInTheDocument();
    expect(screen.getByLabelText("Choisir des fichiers")).toHaveAttribute(
      "accept",
      "application/pdf,.pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,.docx",
    );
    expect(screen.getByRole("link", { name: "Dépôt" })).toBeInTheDocument();
  });

  it("envoie chaque fichier choisi ou glissé et affiche la réponse du serveur", async () => {
    const fetchMock = serveur();
    renderApp("/depot");

    await choisir(pdf("nouveau.pdf"), pdf("copie.pdf"), pdf("oubli.pdf"));
    const zone = screen.getByText(/Glissez ici des documents PDF ou Word/).parentElement as HTMLElement;
    fireEvent.drop(zone, {
      dataTransfer: { files: [pdf("v2.pdf"), new File(["texte"], "notes.txt")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Retirer oubli.pdf" }));

    const choisis = screen.getByRole("list", { name: "Fichiers choisis" });
    expect(within(choisis).getAllByRole("listitem")).toHaveLength(4);
    fireEvent.click(screen.getByRole("button", { name: "Déposer les 4 fichiers" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Terminé : 4 fichier(s) traité(s).",
    );
    const resultat = screen.getByRole("region", { name: "Résultat du dépôt" });
    const lignes = within(resultat).getAllByRole("listitem");
    expect(lignes.map((l) => within(l).getByText(/^(Déposé|Déjà connu|Remplacé|Refusé)$/).textContent))
      .toEqual(["Déposé", "Déjà connu", "Remplacé", "Refusé"]);
    expect(lignes[3]).toHaveTextContent("« notes.txt » n'est pas un PDF");
    expect(within(lignes[0] as HTMLElement).getByRole("link")).toHaveAttribute(
      "href",
      "/rapports/41",
    );
    expect(within(lignes[3] as HTMLElement).queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Suivre la file" })).toHaveAttribute("href", "/suivi");

    // One request per file, in order; the removed file is never sent.
    const envois = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(envois.map(([, init]) => nomEnvoye(init))).toEqual([
      "nouveau.pdf",
      "copie.pdf",
      "v2.pdf",
      "notes.txt",
    ]);
    expect(screen.queryByRole("list", { name: "Fichiers choisis" })).not.toBeInTheDocument();
  });

  it("annonce les archives et détaille le résultat de chaque document d'un .zip", async () => {
    const fetchMock = serveur();
    renderApp("/depot");

    expect(
      await screen.findByText(/Archive \.zip : 200 Mo et 200 documents au plus/),
    ).toBeInTheDocument();
    const zip = new File(["PK"], "lot.zip", { type: "application/zip" });
    Object.defineProperty(zip, "size", { value: 120 * 1024 * 1024 }); // under the archive cap
    await choisir(zip);
    expect(screen.queryByText(/Trop volumineux/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Déposer le fichier" }));

    const documents = await screen.findByRole("list", { name: "Documents de lot.zip" });
    expect(screen.getByText("2 document(s) dans l'archive")).toBeInTheDocument();
    const lignes = within(documents).getAllByRole("listitem") as HTMLElement[];
    expect(lignes).toHaveLength(2);
    expect(lignes[0]).toHaveTextContent("Déposé");
    expect(within(lignes[0] as HTMLElement).getByRole("link")).toHaveAttribute(
      "href",
      "/rapports/60",
    );
    expect(lignes[1]).toHaveTextContent("Refusé");
    expect(lignes[1]).toHaveTextContent("chemin refusé dans l'archive");
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });

  it("liste les rapports d'une liasse découpée, avec un lien vers chacun", async () => {
    serveur();
    renderApp("/depot");

    await choisir(pdf("liasse.pdf"));
    fireEvent.click(screen.getByRole("button", { name: "Déposer le fichier" }));

    expect(await screen.findByText("Rapports créés :")).toBeInTheDocument();
    const liste = screen.getByRole("list", { name: "Rapports issus de liasse.pdf" });
    const rapports = within(liste).getAllByRole("listitem") as HTMLElement[];
    expect(rapports.map((r) => r.textContent)).toEqual([
      "Rapport n° 50pages 1–4",
      "Rapport n° 51Amiantepage 5",
      "Rapport n° 52",
    ]);
    expect(within(rapports[1] as HTMLElement).getByRole("link")).toHaveAttribute(
      "href",
      "/rapports/51",
    );
    // No single "Voir le rapport" link for a bundle: each report has its own.
    expect(screen.queryByRole("link", { name: /Voir le rapport/ })).not.toBeInTheDocument();
  });

  it("signale avant l'envoi un fichier trop gros, sans l'empêcher (le serveur décide)", async () => {
    const fetchMock = serveur();
    renderApp("/depot");

    const gros = pdf("gros.pdf");
    // jsdom cannot hold 51 MB in memory: only the announced size matters here.
    Object.defineProperty(gros, "size", { value: 51 * 1024 * 1024 });
    await choisir(pdf("nouveau.pdf"), gros);

    const choisis = screen.getByRole("list", { name: "Fichiers choisis" });
    const [petit, grand] = within(choisis).getAllByRole("listitem") as HTMLElement[];
    expect(within(grand as HTMLElement).getByText(/Trop volumineux/)).toHaveTextContent(
      "plus de 50 Mo",
    );
    expect(within(petit as HTMLElement).queryByText(/Trop volumineux/)).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Un fichier dépasse la taille maximale (50 Mo par fichier, 200 Mo par archive)",
    );

    // Removing it clears the warning; nothing has been sent yet.
    fireEvent.click(screen.getByRole("button", { name: "Retirer gros.pdf" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("laisse envoyer un fichier signalé trop gros : le serveur a le dernier mot", async () => {
    const fetchMock = mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports/limites-depot") return { body: LIMITES };
      if (url.pathname === "/api/rapports" && init?.method === "POST") {
        const resultat: ResultatDepot = {
          fichier: "gros.pdf",
          action: "refuse",
          rapport_id: null,
          ...aucun,
          message: "« gros.pdf » dépasse 50 Mo",
        };
        return { body: { resultats: [resultat] } };
      }
      return { status: 404, body: { detail: "inconnu" } };
    });
    renderApp("/depot");
    const gros = pdf("gros.pdf");
    Object.defineProperty(gros, "size", { value: 60 * 1024 * 1024 });
    await choisir(gros);

    fireEvent.click(screen.getByRole("button", { name: "Déposer le fichier" }));
    expect(await screen.findByText("Refusé")).toBeInTheDocument();
    expect(screen.getByText("« gros.pdf » dépasse 50 Mo")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });

  it("continue après une erreur d'envoi et la montre sur la ligne du fichier", async () => {
    serveur();
    renderApp("/depot");

    await choisir(pdf("panne.pdf"), pdf("nouveau.pdf"));
    fireEvent.click(screen.getByRole("button", { name: "Déposer les 2 fichiers" }));

    expect(await screen.findByText("Terminé : 2 fichier(s) traité(s).")).toBeInTheDocument();
    expect(screen.getByText("Erreur")).toBeInTheDocument();
    expect(screen.getByText("Erreur interne.")).toBeInTheDocument();
    expect(screen.getByText("Déposé")).toBeInTheDocument();
  });

  it("affiche le refus du serveur à un lecteur, sans zone d'envoi", async () => {
    mockFetch((url) =>
      url.pathname === "/api/moi"
        ? { body: ANONYME }
        : {
            status: 403,
            body: { detail: "Action réservée au rôle « relecteur » (votre rôle : lecteur)." },
          },
    );
    renderApp("/depot");

    expect(await screen.findByRole("alert")).toHaveTextContent("Action réservée au rôle");
    expect(screen.queryByLabelText("Choisir des fichiers")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Dépôt" })).not.toBeInTheDocument();
  });
});
