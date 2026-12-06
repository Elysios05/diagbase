// Dashboard: headline numbers, pipeline progress, drift alerts, health; self-test, journal and
// extraction cap for administrators only. The server's answers are faked (fictitious data).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  Autotest,
  JournalExploitation,
  ProgressionPipeline,
  Sante,
  TableauDeBord,
} from "../api/client";
import { frDuree, ilYA } from "../labels";
import { RELECTEUR } from "../fixtures";
import { mockFetch, renderApp } from "../test-utils";

const ADMIN = {
  ...RELECTEUR,
  login: "admin",
  nom: "Admin démo",
  role: "admin",
};
const LECTEUR = {
  ...RELECTEUR,
  login: "lecteur",
  nom: "Lecteur démo",
  role: "lecteur",
};

const TABLEAU: TableauDeBord = {
  nb_rapports: 120,
  volumes: { DISCOVERED: 30, EXTRACTING: 2, REVIEW_REQUIRED: 8, COMMITTED: 80 },
  en_cours: 32,
  termines: 80,
  valides_auto: 64,
  taux_validation_auto: 0.8,
  seuil_qualite: 60,
  file_de_revue: 8,
  plus_ancien_en_revue_jours: 2,
  cout_ia_total: 1.25,
  cout_ia_par_rapport: 0.0104,
  worker_dernier_battement_s: 12,
  scores_par_jour: [],
  scores_par_type: {},
  diagnostics_par_type: {},
  expirent_sous_90_jours: 0,
  alias: { nombre: 0, utilisations: 0 },
  derive: {},
  alertes_derive: [
    {
      dimension: "type",
      valeur: "DPE",
      moyenne_recente: 60,
      moyenne_precedente: 85,
      baisse_points: 25,
      n_recent: 20,
      n_precedent: 20,
      depuis: "2026-12-03T10:00:00",
      jusqua: "2026-12-05T10:00:00",
      message: "Le score moyen du type de diagnostic DPE a baissé de 25,0 points.",
    },
  ],
  seuil_derive_points: 10,
};

const PROGRESSION: ProgressionPipeline = {
  par_etat: {},
  total: 120,
  termines: 80,
  en_attente_humaine: 8,
  en_file: 32,
  debit_par_minute: 4,
  fenetre_minutes: 5,
  reste_minutes: 8,
  pourcentage: 73.3,
  debit_max: null,
};

const SANTE: Sante = {
  statut: "ok",
  version: "0.9.0",
  worker_dernier_battement: null,
};

const AUTOTEST: Autotest = {
  ok: false,
  controles: [
    { controle: "base", ok: true, detail: "sqlite" },
    { controle: "lecture seule", ok: false, detail: "rôle non configuré" },
  ],
};

const JOURNAL: JournalExploitation = {
  entrees: [
    {
      id: 9,
      horodatage: "2026-12-05T10:00:00",
      rapport_id: null,
      evenement: "configuration",
      transition: "∅ → ∅",
      acteur: "admin",
      detail: "seuil qualité : 60 → 65",
    },
    {
      id: 8,
      horodatage: "2026-12-05T09:59:00",
      rapport_id: 42,
      evenement: "transition",
      transition: "PARSED → VALIDATED",
      acteur: "worker",
      detail: null,
    },
  ],
};

function serveur(moi: object, progression: ProgressionPipeline = PROGRESSION) {
  let plafond = progression.debit_max; // the cap "stored" by the fake server
  return mockFetch((url, init) => {
    switch (url.pathname) {
      case "/api/moi":
        return { body: moi };
      case "/api/tableau-de-bord":
        return { body: TABLEAU };
      case "/api/pipeline/progression":
        return { body: { ...progression, debit_max: plafond } };
      case "/api/health":
        return { body: SANTE };
      case "/api/admin/autotest":
        return { body: AUTOTEST };
      case "/api/admin/journal":
        return { body: JOURNAL };
      case "/api/admin/debit": {
        const corps = JSON.parse(String(init?.body)) as {
          debit_extractions_minute: number;
        };
        if (corps.debit_extractions_minute < 0) {
          return {
            status: 400,
            body: { detail: "Le débit doit être compris entre 0 et 10000." },
          };
        }
        plafond = corps.debit_extractions_minute || null;
        return { body: { debit_extractions_minute: plafond } };
      }
      default:
        return { status: 404, body: { detail: "inconnu" } };
    }
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TableauPage", () => {
  it("montre les indicateurs, la progression, les dérives et la santé à un lecteur", async () => {
    const fetchMock = serveur(LECTEUR);
    renderApp("/tableau-de-bord");

    expect(await screen.findByText("Rapports reçus")).toBeInTheDocument();
    expect(screen.getByText("80 %")).toBeInTheDocument();
    expect(screen.getByText("64 sur 80 rapports versés · seuil 60/100")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /le plus ancien attend/ })).toHaveAttribute(
      "href",
      "/suivi?statut=REVIEW_REQUIRED",
    );
    expect(screen.getByText("1,25 $")).toBeInTheDocument();

    // Progress (issue #56).
    expect(await screen.findByText("73,3 %")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("value", "73.3");
    expect(screen.getByText("environ 8 min")).toBeInTheDocument();
    expect(screen.getByText("sans plafond")).toBeInTheDocument();

    // Volumes link to the filtered follow-up.
    expect(screen.getByRole("link", { name: "Déposé" })).toHaveAttribute(
      "href",
      "/suivi?statut=DISCOVERED",
    );

    // Drift alert with the server's explanation.
    const derives = screen.getByRole("region", { name: "Dérive des scores" });
    expect(within(derives).getByText("Type de diagnostic : DPE")).toBeInTheDocument();
    expect(within(derives).getByText(/a baissé de 25,0 points/)).toBeInTheDocument();
    expect(within(derives).getByText(/dès une baisse de 10 points/)).toBeInTheDocument();

    // Health and heartbeat.
    expect(await screen.findByText("version 0.9.0", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("il y a 12 s")).toBeInTheDocument();

    // Administrator sections are not shown, and never requested.
    expect(screen.queryByRole("heading", { name: "Auto-test" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Journal récent" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Extractions lancées par minute/)).not.toBeInTheDocument();
    const appels = fetchMock.mock.calls.map(([input]) => String(input));
    expect(appels.some((u) => u.includes("/api/admin/"))).toBe(false);
  });

  it("explique un temps restant inconnu et une file vide", async () => {
    serveur(LECTEUR, {
      ...PROGRESSION,
      reste_minutes: null,
      debit_par_minute: 0,
    });
    renderApp("/tableau-de-bord");
    expect(
      await screen.findByText("inconnu : aucun rapport n'est sorti de la file depuis 5 min"),
    ).toBeInTheDocument();
  });

  it("laisse l'administrateur lancer l'auto-test et lire le journal", async () => {
    serveur(ADMIN);
    renderApp("/tableau-de-bord");

    const journal = await screen.findByRole("region", {
      name: "Journal récent",
    });
    expect(await within(journal).findByText("seuil qualité : 60 → 65")).toBeInTheDocument();
    expect(within(journal).getByRole("link", { name: "n° 42" })).toHaveAttribute(
      "href",
      "/rapports/42",
    );
    expect(within(journal).getByText("PARSED → VALIDATED")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Lancer l'auto-test" }));
    expect(await screen.findByText("Au moins un contrôle échoue")).toBeInTheDocument();
    expect(screen.getByText("— rôle non configuré", { exact: false })).toBeInTheDocument();
  });

  it("enregistre le plafond d'extractions et affiche le refus du serveur", async () => {
    const fetchMock = serveur(ADMIN);
    renderApp("/tableau-de-bord");

    const champ = await screen.findByLabelText(/Extractions lancées par minute/);
    const bouton = screen.getByRole("button", {
      name: "Enregistrer le plafond",
    });
    expect(bouton).toBeDisabled();

    fireEvent.change(champ, { target: { value: "30" } });
    fireEvent.click(bouton);
    expect(
      await screen.findByText("Plafond enregistré : 30 extraction(s) par minute au plus."),
    ).toBeInTheDocument();
    const envoi = fetchMock.mock.calls.find(([input]) => String(input) === "/api/admin/debit");
    expect(envoi?.[1]?.method).toBe("PUT");
    expect(JSON.parse(String(envoi?.[1]?.body))).toEqual({
      debit_extractions_minute: 30,
    });

    fireEvent.change(champ, { target: { value: "0" } });
    fireEvent.click(bouton);
    expect(
      await screen.findByText("Plafond retiré : les extractions ne sont plus limitées."),
    ).toBeInTheDocument();

    fireEvent.change(champ, { target: { value: "-3" } });
    fireEvent.submit(champ.closest("form")!);
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Le débit doit être compris"),
    );
  });

  it("propose le lien Tableau de bord à tout le monde", async () => {
    serveur(LECTEUR);
    renderApp("/suivi");
    expect(await screen.findByRole("link", { name: "Tableau de bord" })).toHaveAttribute(
      "href",
      "/tableau-de-bord",
    );
  });
});

describe("durées", () => {
  it("écrit les durées en français", () => {
    expect(frDuree(0.4)).toBe("moins d'une minute");
    expect(frDuree(12)).toBe("12 min");
    expect(frDuree(125)).toBe("2 h 05");
    expect(ilYA(40)).toBe("il y a 40 s");
    expect(ilYA(180)).toBe("il y a 3 min");
  });
});
