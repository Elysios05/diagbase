// Issue #215, outputs: export links of the follow-up and of the review queue (filters of the
// screen in the address), and the webhooks section of the administration (fictitious data).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EnvoiWebhook, ListeWebhooks, WebhookCree } from "../api/client";
import { RELECTEUR } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const ADMIN = { ...RELECTEUR, login: "admin", nom: "Admin démo", role: "admin" };

const COMPTEURS = {
  DISCOVERED: 0,
  EXTRACTING: 0,
  EXTRACTED: 0,
  PARSED: 0,
  VALIDATED: 0,
  COMMITTED: 0,
  ARCHIVED: 0,
  REVIEW_REQUIRED: 0,
  REJECTED: 0,
  ERROR: 0,
};

const EVENEMENTS = [
  { code: "rapport.verse", libelle: "Rapport versé" },
  { code: "rapport.en_revue", libelle: "Rapport mis en revue" },
  { code: "rapport.erreur", libelle: "Rapport en erreur" },
];

const HOOK = {
  id: 3,
  url: "https://recepteur.exemple.test/diagbase",
  secret_masque: "••••c0de",
  evenements: ["rapport.verse", "rapport.erreur"],
  domaine: "factures",
  actif: true,
  cree_par: "admin",
  cree_le: "2026-12-23T10:00:00",
  nb_en_attente: 1,
  nb_echecs: 0,
};

const ENVOI: EnvoiWebhook = {
  id: 9,
  webhook_id: 3,
  url: HOOK.url,
  evenement: "rapport.verse",
  rapport_id: 41,
  statut: "en_attente",
  tentatives: 2,
  prochain_essai: "2026-12-23T10:35:00",
  dernier_code: 503,
  derniere_erreur: "Réponse HTTP 503.",
  cree_le: "2026-12-23T10:00:00",
  envoye_le: null,
};

function liens(nom: RegExp) {
  return screen.getAllByRole("link", { name: nom }).map((l) => l.getAttribute("href"));
}

describe("Exports", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("le suivi propose CSV et Excel avec l'état et le domaine choisis", async () => {
    window.localStorage.setItem("diagbase.domaine", "factures");
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/rapports") return { body: { compteurs: COMPTEURS, rapports: [] } };
      return { status: 404, body: { detail: "inconnu" } };
    });
    renderApp("/suivi?statut=COMMITTED");
    await screen.findByText("Aucun rapport pour ce filtre.");
    expect(liens(/Exporter en (CSV|Excel)/)).toEqual([
      "/api/rapports/export?format=csv&statut=COMMITTED&domaine=factures",
      "/api/rapports/export?format=xlsx&statut=COMMITTED&domaine=factures",
    ]);
  });

  it("la file de revue propose CSV et Excel, sans filtre pour « Tous »", async () => {
    mockFetch((url) => {
      if (url.pathname === "/api/moi") return { body: RELECTEUR };
      if (url.pathname === "/api/revue") {
        return {
          body: {
            regle: "impact puis ancienneté",
            rapports: [
              {
                id: 7,
                fichier: "dpe.pdf",
                format: "pdf",
                statut: "REVIEW_REQUIRED",
                type: "DPE",
                domaine: "immobilier",
                score: 40,
                retry_structure: 0,
                retry_donnees: 0,
                depose_le: "2026-12-23T09:00:00",
                depose_par: "relecteur",
                maj_le: null,
                nb_desaccords: 0,
                erreurs_bloquantes: [],
                verrou_par: null,
                ocr: false,
                cout_ia: 0,
                message: null,
                tiers: null,
                montant: null,
                rang: 1,
                impact: 1,
                en_revue_depuis: "2026-12-23T09:00:00",
              },
            ],
          },
        };
      }
      if (url.pathname === "/api/revue/triage") return { body: { groupes: [], illisibles: [] } };
      return { status: 404, body: { detail: "inconnu" } };
    });
    renderApp("/revue");
    await screen.findByRole("link", { name: "dpe.pdf" });
    expect(liens(/Exporter en (CSV|Excel)/)).toEqual([
      "/api/revue/export?format=csv",
      "/api/revue/export?format=xlsx",
    ]);
  });
});

describe("Webhooks", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  function serveur(liste: ListeWebhooks) {
    return mockFetch((url, init) => {
      if (url.pathname === "/api/moi") return { body: ADMIN };
      if (url.pathname === "/api/admin/webhooks" && init?.method === "POST") {
        const cree: WebhookCree = {
          ...HOOK,
          id: 4,
          url: "https://autre.exemple.test/x",
          domaine: null,
          secret: "s3cr3t-tire-au-hasard-0123456789",
        };
        return { status: 201, body: cree };
      }
      if (url.pathname === "/api/admin/webhooks") return { body: liste };
      if (url.pathname === "/api/admin/webhooks/envois") return { body: { envois: [ENVOI] } };
      if (url.pathname === "/api/admin/webhooks/3/test") return { status: 201, body: ENVOI };
      if (url.pathname === "/api/admin/webhooks/3" && init?.method === "PATCH") {
        return { body: { ...HOOK, actif: false } };
      }
      if (url.pathname === "/api/admin/webhooks/3" && init?.method === "DELETE") {
        return { body: { statut: "supprimé" } };
      }
      return { status: 404, body: { detail: "inconnu" } };
    });
  }

  const LISTE: ListeWebhooks = {
    webhooks: [HOOK],
    evenements: EVENEMENTS,
    signature: "X-DiagBase-Signature",
    urls_internes_permises: false,
  };

  it("liste les webhooks et le journal des envois", async () => {
    serveur(LISTE);
    renderApp("/admin");
    const section = await screen.findByRole("region", { name: "Webhooks" });
    const [cellule] = await within(section).findAllByText(HOOK.url);
    const ligne = (cellule as HTMLElement).closest("tr") as HTMLElement;
    expect(ligne).toHaveTextContent("Rapport versé, Rapport en erreur");
    expect(ligne).toHaveTextContent("Factures fournisseurs");
    expect(ligne).toHaveTextContent("secret ••••c0de");
    expect(ligne).toHaveTextContent("1 en attente · 0 échec(s)");
    const journal = await within(section).findByRole("table", { name: "Journal des envois" });
    expect(journal).toHaveTextContent("En attente");
    expect(journal).toHaveTextContent("2 tentative(s)");
    expect(journal).toHaveTextContent("HTTP 503");
    expect(within(section).getByText(/adresses internes .* sont refusées/)).toBeInTheDocument();
  });

  it("ajoute un webhook et montre son secret une seule fois", async () => {
    const fetchMock = serveur({ ...LISTE, webhooks: [] });
    renderApp("/admin");
    const form = await screen.findByRole("form", { name: "Ajouter un webhook" });
    fireEvent.change(within(form).getByLabelText("Adresse de réception"), {
      target: { value: "https://autre.exemple.test/x" },
    });
    fireEvent.click(within(form).getByLabelText("Rapport mis en revue")); // unchecked
    fireEvent.click(within(form).getByRole("button", { name: "Ajouter le webhook" }));

    expect(await screen.findByText(/affiché une seule fois/)).toHaveTextContent(
      "s3cr3t-tire-au-hasard-0123456789",
    );
    const post = fetchMock.mock.calls.find(
      ([input, init]) => String(input) === "/api/admin/webhooks" && init?.method === "POST",
    );
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      url: "https://autre.exemple.test/x",
      secret: null,
      evenements: ["rapport.verse", "rapport.erreur"],
      domaine: null,
    });
  });

  it("teste, met en pause et supprime après confirmation", async () => {
    const fetchMock = serveur(LISTE);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp("/admin");
    const section = await screen.findByRole("region", { name: "Webhooks" });
    await within(section).findAllByText(HOOK.url);

    fireEvent.click(within(section).getByRole("button", { name: "Tester" }));
    expect(await within(section).findByText(/Test mis en file/)).toBeInTheDocument();
    fireEvent.click(within(section).getByRole("button", { name: "Mettre en pause" }));
    expect(await within(section).findByText("Webhook mis en pause.")).toBeInTheDocument();
    fireEvent.click(within(section).getByRole("button", { name: "Supprimer" }));
    expect(await within(section).findByText("Webhook supprimé.")).toBeInTheDocument();
    expect(window.confirm).toHaveBeenCalledWith(
      `Supprimer le webhook vers ${HOOK.url} et son journal d'envois ?`,
    );
    await waitFor(() => {
      const methodes = fetchMock.mock.calls
        .filter(([input]) => String(input).startsWith("/api/admin/webhooks/3"))
        .map(([, init]) => init?.method);
      expect(methodes).toEqual(["POST", "PATCH", "DELETE"]);
    });
  });
});
