// Small wrapper around fetch() for the DiagBase JSON API.
// The session is an httpOnly cookie set by POST /api/connexion: the browser sends it
// by itself, so the app never stores a password or a token.
import type { components } from "./schema";

// Types generated from the FastAPI schema (`npm run gen:api`).
type Schemas = components["schemas"];
export type Moi = Schemas["Moi"];
export type ChangementMdp = Schemas["ChangementMdp"];
export type Connecte = Schemas["Connecte"];
export type Statut = Schemas["Statut"];
export type RapportResume = Schemas["RapportResume"];
export type ListeRapports = Schemas["ListeRapports"];
export type RapportDetail = Schemas["RapportDetail"];
export type LiasseOrigine = Schemas["LiasseOrigine"];
export type BienIdentite = Schemas["BienIdentite"];
export type DiagnosticVerse = Schemas["DiagnosticVerse"];
export type EvenementJournal = Schemas["EvenementJournal"];
export type ScoreExplique = Schemas["ScoreExplique"];
export type CritereExplique = Schemas["CritereExplique"];
export type FileRevue = Schemas["FileRevue"];
export type EntreeRevue = Schemas["EntreeRevue"];
export type EcranRevue = Schemas["EcranRevue"];
export type TexteRapport = Schemas["TexteRapport"];
export type Zone = Schemas["Zone"];
export type ChampDeuxLectures = Schemas["ChampDeuxLectures"];
export type Lecture = Schemas["Lecture"];
export type ConfianceChamp = Schemas["ConfianceChamp"];
export type NiveauConfiance = ConfianceChamp["niveau"];
export type FormatDocument = RapportResume["format"];
export type Desaccord = Schemas["Desaccord"];
export type Choix = Schemas["Choix"];
export type DecisionIn = Schemas["DecisionIn"];
export type ResultatRevue = Schemas["ResultatRevue"];
export type ChampExtrait = Schemas["ChampExtrait"];
export type Triage = Schemas["Triage"];
export type GroupeCause = Schemas["GroupeCause"];
export type GroupeIllisible = Schemas["GroupeIllisible"];
export type ResultatLot = Schemas["ResultatLot"];
export type ResultatDepot = Schemas["ResultatDepot"];
export type RapportDepose = Schemas["RapportDepose"];
export type ReponseDepot = Schemas["ReponseDepot"];
export type LimitesDepot = Schemas["LimitesDepot"];
export type ReponseRequete = Schemas["ReponseRequete"];
export type RefusRequete = Schemas["RefusRequete"];
export type VarianteProposee = Schemas["VarianteProposee"];
export type VarianteIn = Schemas["VarianteIn"];
export type Historique = Schemas["Historique"];
export type EntreeHistorique = Schemas["EntreeHistorique"];
export type Suggestion = Schemas["SuggestionOut"];
export type DetailColonne = Schemas["DetailColonne"];
export type SchemaRequetes = Schemas["SchemaRequetes"];
export type ColonneVue = Schemas["ColonneVue"];
export type Filtre = Schemas["Filtre"];
/** What to export: a query number (its stored SQL), or the question / filters to run again. */
export type DemandeExport = Schemas["ExportIn"];
export type Operateur = Filtre["operateur"];
export type FormatExport = "csv" | "xlsx";
export type Doublons = Schemas["Doublons"];
export type BienDoublon = Schemas["BienDoublon"];
export type ApercuFusion = Schemas["ApercuFusion"];
export type FicheBien = Schemas["FicheBien"];
export type ResultatFusion = Schemas["ResultatFusion"];
export type FusionHistorique = Schemas["FusionHistorique"];
export type ListeFusions = Schemas["ListeFusions"];
export type DoublonsDiagnostiqueurs = Schemas["DoublonsDiagnostiqueurs"];
export type GroupeDiagnostiqueurs = Schemas["GroupeDiagnostiqueurs"];
export type MembreDiagnostiqueur = Schemas["MembreDiagnostiqueur"];
export type ApercuDiagnostiqueurs = Schemas["ApercuDiagnostiqueurs"];
export type ResultatFusionDiagnostiqueurs = Schemas["ResultatFusionDiagnostiqueurs"];
export type AttenteRelecteur = Schemas["AttenteRelecteur"];
export type ResultatStandardisation = Schemas["ResultatStandardisation"];
export type ListeAlias = Schemas["ListeAlias"];
export type AliasAppris = Schemas["AliasAppris"];
export type ListeReferences = Schemas["ListeReferences"];
export type RegistreReference = Schemas["RegistreReference"];
export type EntreeReference = Schemas["EntreeReference"];
export type Parametres = Schemas["Parametres"];
export type ListeWebhooks = Schemas["ListeWebhooks"];
export type WebhookOut = Schemas["WebhookOut"];
export type WebhookCree = Schemas["WebhookCree"];
export type WebhookIn = Schemas["WebhookIn"];
export type EnvoiWebhook = Schemas["EnvoiOut"];
export type ListeUtilisateurs = Schemas["ListeUtilisateurs"];
export type CompteUtilisateur = Schemas["CompteUtilisateur"];
export type Role = Schemas["Role"];
export type TableauDeBord = Schemas["TableauDeBord"];
export type AlerteWorker = Schemas["AlerteWorker"];
export type AlerteDerive = Schemas["AlerteDerive"];
export type ProgressionPipeline = Schemas["ProgressionPipeline"];
export type Sante = Schemas["Sante"];
export type Autotest = Schemas["Autotest"];
export type JournalExploitation = Schemas["JournalExploitation"];
export type EntreeJournal = Schemas["EntreeJournal"];
export type TypeDiagnosticOption = Schemas["TypeDiagnosticOption"];
export type ReponseAssistant = Schemas["ReponseAssistantOut"];
export type SourceAssistant = Schemas["SourceOut"];
export type RouteAssistant = ReponseAssistant["route"];
export type PassageRapport = Schemas["PassageRapport"];
export type ChangementValeur = Schemas["ChangementValeur"];
export type ListeDomaines = Schemas["ListeDomaines"];
export type DomaineInfo = Schemas["DomaineInfo"];
export type ChampDocument = Schemas["ChampDocument"];
export type ListeDocument = Schemas["ListeDocument"];
export type CelluleListe = Schemas["CelluleListe"];
export type SourceChangement = ChangementValeur["source"];

/** An API error, with the French message written by the server (`detail`).
 *  `corps` keeps the whole JSON answer: a refused query also sends its SQL. */
export class ApiError extends Error {
  status: number;
  corps: unknown;

  constructor(status: number, message: string, corps: unknown = null) {
    super(message);
    this.status = status;
    this.corps = corps;
  }
}

/** The refusal of a query (status 400 with `motif`), or null for any other error. */
export function refusDe(error: unknown): RefusRequete | null {
  if (!(error instanceof ApiError) || error.status !== 400) return null;
  const corps = error.corps;
  if (
    corps &&
    typeof corps === "object" &&
    "motif" in corps &&
    typeof corps.motif === "string"
  ) {
    return corps as RefusRequete;
  }
  return null;
}

/** Code sent with the 409 of a decision when an alias links two different parcels (#82). */
export const CODE_ALIAS_A_CONFIRMER = "alias_cadastre_a_confirmer";

/** True when the server refused the decision until the alias is confirmed with a reason. */
export function aliasAConfirmer(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.status !== 409) return false;
  const corps = error.corps;
  return (
    !!corps &&
    typeof corps === "object" &&
    "code" in corps &&
    corps.code === CODE_ALIAS_A_CONFIRMER
  );
}

/** Path of the original document, PDF or Word (opened by the browser itself, not by fetch).
 * A PDF opens in the browser; a Word document (.docx) is downloaded. */
export function documentUrl(rapportId: number): string {
  return `/api/rapports/${rapportId}/document`;
}

/** The whole bundle (« liasse ») a report was split from: a PDF opened by the browser. */
export function liasseUrl(rapportId: number): string {
  return `/api/rapports/${rapportId}/liasse`;
}

/** One page of a PDF as an image (#105). The width is the server's default (1000 px). */
export function pageUrl(rapportId: number, page: number): string {
  return `/api/rapports/${rapportId}/pages/${page}`;
}

/** Turns a failed response into an ApiError carrying the server's French message. */
async function erreurDe(response: Response): Promise<ApiError> {
  let message = `Erreur ${response.status}`;
  let body: unknown = null;
  try {
    body = await response.json();
    if (
      body &&
      typeof body === "object" &&
      "detail" in body &&
      typeof body.detail === "string"
    ) {
      message = body.detail;
    }
  } catch {
    // Body is not JSON: keep the generic message.
  }
  return new ApiError(response.status, message, body);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) throw await erreurDe(response);
  return (await response.json()) as T;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function putJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** `path` with `domaine=<code>` added; unchanged for « Tous » (null): every domain. */
function avecDomaine(path: string, domaine: string | null): string {
  if (!domaine) return path;
  const separateur = path.includes("?") ? "&" : "?";
  return `${path}${separateur}domaine=${encodeURIComponent(domaine)}`;
}

/** `{ domaine }` to spread in a request body, or nothing for « Tous » (null): the body is
 *  then exactly the one sent before domains existed. */
export function champDomaine(domaine: string | null): { domaine?: string } {
  return domaine ? { domaine } : {};
}

/** Address of the JSON backup: a plain link, the browser downloads it with the session cookie. */
export const SAUVEGARDE_URL = "/api/admin/sauvegarde";

/** Address of a registry's CSV export (same columns as its reference file): a plain link. */
export function exportReferenceUrl(code: string): string {
  return `/api/admin/references/${encodeURIComponent(code)}/export.csv`;
}

/** Address of the CSV / Excel export of the follow-up list, with the filters of the screen:
 *  a plain link, the browser downloads the file with the session cookie (issue #215). */
export function exportSuiviUrl(
  format: FormatExport,
  statut: Statut | null,
  domaine: string | null,
): string {
  const path = `/api/rapports/export?format=${format}${statut ? `&statut=${statut}` : ""}`;
  return avecDomaine(path, domaine);
}

/** Address of the CSV / Excel export of the review queue (same order, same domain). */
export function exportRevueUrl(format: FormatExport, domaine: string | null): string {
  return avecDomaine(`/api/revue/export?format=${format}`, domaine);
}

// One function per endpoint used by the screens.
export const api = {
  moi: () => request<Moi>("/api/moi"),
  connexion: (login: string, motDePasse: string) =>
    postJson<Connecte>("/api/connexion", { login, mot_de_passe: motDePasse }),
  deconnexion: () => postJson<{ statut: string }>("/api/deconnexion", {}),
  changerMotDePasse: (body: ChangementMdp) =>
    postJson<{ statut: string }>("/api/moi/mot-de-passe", body),
  /** The domains and their document types (labels of the header selector and of badges). */
  domaines: () => request<ListeDomaines>("/api/domaines"),
  rapports: (statut: Statut | null, domaine: string | null = null) => {
    const params = new URLSearchParams({ limite: "300" });
    if (statut) params.set("statut", statut);
    if (domaine) params.set("domaine", domaine);
    return request<ListeRapports>(`/api/rapports?${params}`);
  },
  rapport: (id: number) => request<RapportDetail>(`/api/rapports/${id}`),
  score: (id: number) => request<ScoreExplique>(`/api/rapports/${id}/score`),
  typesDiagnostic: () =>
    request<TypeDiagnosticOption[]>("/api/rapports/types-diagnostic"),
  /** ERROR -> back to the start of the pipeline (administrators, reason journaled). */
  relancerErreur: (id: number, motif: string) =>
    postJson<RapportResume>(`/api/rapports/${id}/relance-erreur`, { motif }),
  /** Back to extraction with the chosen type (reviewers; report in review or in error). */
  reclasser: (id: number, typeDiagnostic: string, motif: string) =>
    postJson<RapportResume>(`/api/rapports/${id}/reclasser`, {
      type_diagnostic: typeDiagnostic,
      motif: motif || null,
    }),

  /** Text read from the document: the preview of a Word document, which browsers cannot show. */
  texteRapport: (id: number) => request<TexteRapport>(`/api/rapports/${id}/texte`),

  // Deposit (role "relecteur", checked by the server).
  limitesDepot: () => request<LimitesDepot>("/api/rapports/limites-depot"),
  /** Sends PDF and Word files as a multipart form; the browser sets the Content-Type itself.
   *  `domaine`: the domain of every file; null = detected by the server. */
  deposer: (fichiers: File[], domaine: string | null = null) => {
    const form = new FormData();
    for (const f of fichiers) form.append("fichiers", f);
    if (domaine) form.append("domaine", domaine);
    return request<ReponseDepot>("/api/rapports", {
      method: "POST",
      body: form,
    });
  },

  // Review (role "relecteur", checked by the server).
  fileRevue: (domaine: string | null = null) =>
    request<FileRevue>(avecDomaine("/api/revue", domaine)),
  /** The counter of the header: reports in review, how many a colleague has open. */
  attenteRelecteur: () => request<AttenteRelecteur>("/api/relecteur/attente"),
  ecranRevue: (id: number) => request<EcranRevue>(`/api/revue/${id}`),
  /** Takes the review lock; `reprendre` takes it over from a colleague (journaled). */
  verrouiller: (id: number, reprendre: boolean) =>
    postJson<{ verrou_par: string }>(
      `/api/revue/${id}/verrou?reprendre=${reprendre}`,
      {},
    ),
  liberer: (id: number) =>
    request<{ statut: string }>(`/api/revue/${id}/verrou`, {
      method: "DELETE",
    }),
  decider: (id: number, decisions: DecisionIn[]) =>
    postJson<ResultatRevue>(`/api/revue/${id}/decisions`, { decisions }),
  /** Accepts the report despite its score; the reason is journaled (5 characters at least). */
  forcer: (id: number, motif: string) =>
    postJson<ResultatRevue>(`/api/revue/${id}/forcer`, { motif }),
  /** Throws the extraction away and starts it again from the PDF. */
  relancer: (id: number) =>
    postJson<RapportResume>(`/api/revue/${id}/relancer`, {}),
  /** Nothing is filed; the PDF can be deposited again. */
  rejeter: (id: number, motif: string) =>
    postJson<RapportResume>(`/api/revue/${id}/rejeter`, { motif }),
  /** The queue grouped by cause (field, document value, reference value). */
  triage: (domaine: string | null = null) =>
    request<Triage>(avecDomaine("/api/revue/triage", domaine)),
  /** One decision for every report of a cause (reports a colleague has open are skipped). */
  decisionLot: (cause: GroupeCause, choix: Choix) =>
    postJson<ResultatLot>("/api/revue/lot", {
      champ: cause.champ,
      valeur_ia: cause.valeur_ia,
      valeur_reference: cause.valeur_reference,
      choix,
    }),
  // Questions (role "lecteur": everybody).
  /** `variantes`: undefined = let the server propose other spellings; [] = exactly what I wrote. */
  question: (question: string, variantes?: VarianteIn[], domaine: string | null = null) =>
    postJson<ReponseRequete>("/api/requetes/question", {
      question,
      variantes_retenues: variantes ?? null,
      ...champDomaine(domaine),
    }),
  /** Expert mode: filters without AI, same guard on the server (real estate only). */
  expert: (filtres: Filtre[], domaine: string | null = null) =>
    postJson<ReponseRequete>("/api/requetes/expert", { filtres, ...champDomaine(domaine) }),
  /** Runs again the SQL stored for an earlier query (no AI: comparable results). */
  rejouer: (requeteId: number) =>
    postJson<ReponseRequete>(`/api/requetes/${requeteId}/rejouer`, {}),
  historique: (domaine: string | null = null) =>
    request<Historique>(avecDomaine("/api/requetes/historique?limite=15", domaine)),
  /** Live suggestions for the text typed so far (empty under 2 letters). */
  suggestions: (debut: string, domaine: string | null = null) =>
    request<Schemas["Suggestions"]>(
      avecDomaine(`/api/requetes/suggestions?q=${encodeURIComponent(debut)}`, domaine),
    ),
  schemaRequetes: (domaine: string | null = null) =>
    request<SchemaRequetes>(avecDomaine("/api/requetes/schema", domaine)),
  /** Downloads the rows of a query as a CSV or XLSX file: the stored SQL of a query number is
   *  run again, or the question / filters for a visitor (who has no history, issue #135). */
  exporter: async (demande: DemandeExport, format: FormatExport) => {
    const response = await fetch(`/api/requetes/export?format=${format}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(demande),
    });
    if (!response.ok) throw await erreurDe(response);
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const nom =
      /filename="([^"]+)"/.exec(disposition)?.[1] ??
      `diagbase_requete.${format}`;
    return { fichier: await response.blob(), nom };
  },

  // Dashboard (role "lecteur": everybody; the self-test and the journal are for administrators).
  tableauDeBord: (domaine: string | null = null) =>
    request<TableauDeBord>(avecDomaine("/api/tableau-de-bord", domaine)),
  progression: () => request<ProgressionPipeline>("/api/pipeline/progression"),
  sante: () => request<Sante>("/api/health"),
  autotest: () => request<Autotest>("/api/admin/autotest"),
  journal: (limite: number) =>
    request<JournalExploitation>(`/api/admin/journal?limite=${limite}`),

  // Administration (role "admin", checked by the server on every call).
  doublons: () => request<Doublons>("/api/admin/doublons"),
  /** What a merge would do; nothing is changed. */
  apercuFusion: (sourceId: number, cibleId: number) =>
    request<ApercuFusion>(
      `/api/admin/biens/fusion-apercu?source_id=${sourceId}&cible_id=${cibleId}`,
    ),
  fusionner: (sourceId: number, cibleId: number) =>
    postJson<ResultatFusion>("/api/admin/biens/fusionner", {
      source_id: sourceId,
      cible_id: cibleId,
    }),
  doublonsDiagnostiqueurs: () =>
    request<DoublonsDiagnostiqueurs>("/api/admin/diagnostiqueurs/doublons"),
  /** What merging two diagnosticians would do; nothing is changed. */
  apercuDiagnostiqueurs: (sourceId: number, cibleId: number) =>
    request<ApercuDiagnostiqueurs>(
      `/api/admin/diagnostiqueurs/fusion-apercu?source_id=${sourceId}&cible_id=${cibleId}`,
    ),
  /** Always sent with `confirme: true`: the screen calls it only after the preview. */
  fusionnerDiagnostiqueurs: (sourceId: number, cibleId: number) =>
    postJson<ResultatFusionDiagnostiqueurs>("/api/admin/diagnostiqueurs/fusionner", {
      source_id: sourceId,
      cible_id: cibleId,
      confirme: true,
    }),
  /** Merge history, most recent first (undone ones included). */
  fusions: () => request<ListeFusions>("/api/admin/fusions"),
  /** Refused by the server (409, with the reason) if the data changed since the merge. */
  annulerFusion: (fusionId: number) =>
    request<FusionHistorique>(`/api/admin/fusions/${fusionId}/annuler`, {
      method: "POST",
    }),
  champsStandardisables: () =>
    request<{ champs: string[] }>("/api/admin/standardisation"),
  /** `appliquer` false: only counts the rows that would change. Rewriting a cadastral
   *  reference into a different one is refused (409) unless `motif` is given. */
  standardiser: (
    champ: string,
    variante: string,
    canonique: string,
    appliquer: boolean,
    motif: string | null = null,
  ) =>
    postJson<ResultatStandardisation>("/api/admin/standardiser", {
      champ,
      variante,
      canonique,
      appliquer,
      motif_confirmation: motif,
    }),
  alias: () => request<ListeAlias>("/api/admin/alias"),
  /** Registries of the reference and their entries learnt in review (#219). */
  references: (domaine: string | null) =>
    request<ListeReferences>(avecDomaine("/api/admin/references", domaine)),
  corrigerReference: (code: string, id: number, valeurs: Record<string, string | null>) =>
    putJson<EntreeReference>(`/api/admin/references/${encodeURIComponent(code)}/${id}`, {
      valeurs,
    }),
  retirerReference: (code: string, id: number) =>
    request<{ statut: string }>(`/api/admin/references/${encodeURIComponent(code)}/${id}`, {
      method: "DELETE",
    }),
  supprimerAlias: (id: number) =>
    request<{ statut: string }>(`/api/admin/alias/${id}`, { method: "DELETE" }),
  parametres: () => request<Parametres>("/api/admin/parametres"),
  /** Cap on extractions started per minute; 0 removes it. Journaled by the server. */
  enregistrerDebit: (debit: number) =>
    putJson<{ debit_extractions_minute: number | null }>("/api/admin/debit", {
      debit_extractions_minute: debit,
    }),
  /** Minutes of silence before a worker is reported on the dashboard. Journaled. */
  enregistrerDelaiAlerte: (minutes: number) =>
    putJson<{ alerte_worker_delai_minutes: number }>(
      "/api/admin/alerte-worker",
      {
        alerte_worker_delai_minutes: minutes,
      },
    ),
  enregistrerSeuil: (seuil: number) =>
    putJson<{ seuil_qualite: number }>("/api/admin/parametres", {
      seuil_qualite: seuil,
    }),
  utilisateurs: () => request<ListeUtilisateurs>("/api/admin/utilisateurs"),
  creerCompte: (login: string, nom: string, role: Role, motDePasse: string) =>
    postJson<{ login: string; role: Role }>("/api/admin/utilisateurs", {
      login,
      nom,
      role,
      mot_de_passe: motDePasse,
    }),
  changerRole: (login: string, role: Role) =>
    putJson<{ login: string; role: Role }>(
      `/api/admin/utilisateurs/${encodeURIComponent(login)}/role`,
      {
        role,
      },
    ),
  changerActif: (login: string, actif: boolean) =>
    putJson<{ login: string; actif: boolean }>(
      `/api/admin/utilisateurs/${encodeURIComponent(login)}/actif`,
      { actif },
    ),
  reinitialiserMotDePasse: (login: string, motDePasse: string) =>
    putJson<{ login: string; statut: string }>(
      `/api/admin/utilisateurs/${encodeURIComponent(login)}/mot-de-passe`,
      { mot_de_passe: motDePasse },
    ),
  archiver: () => postJson<{ archives: number }>("/api/admin/archiver", {}),

  // Signed webhooks (administrators, issue #215): configuration, test, delivery log.
  webhooks: () => request<ListeWebhooks>("/api/admin/webhooks"),
  creerWebhook: (body: WebhookIn) => postJson<WebhookCree>("/api/admin/webhooks", body),
  /** Pause (false) or resume (true) a webhook. */
  activerWebhook: (id: number, actif: boolean) =>
    request<WebhookOut>(`/api/admin/webhooks/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actif }),
    }),
  supprimerWebhook: (id: number) =>
    request<{ statut: string }>(`/api/admin/webhooks/${id}`, { method: "DELETE" }),
  /** Queues a « test » event, sent by the worker at its next round. */
  testerWebhook: (id: number) => postJson<EnvoiWebhook>(`/api/admin/webhooks/${id}/test`, {}),
  envoisWebhooks: () =>
    request<{ envois: EnvoiWebhook[] }>("/api/admin/webhooks/envois?limite=50"),

  /** Next report to review after `apres` (null: the queue is empty). */
  suivant: (apres: number | null, domaine: string | null = null) => {
    const params = apres === null ? "" : `?apres=${apres}`;
    return request<{ rapport_id: number | null }>(
      avecDomaine(`/api/revue/suivant${params}`, domaine),
    );
  },

  /** The assistant (#133): `route` forces the guide, the documents or SQL. */
  assistant: (question: string, route?: RouteAssistant, domaine: string | null = null) =>
    postJson<ReponseAssistant>("/api/assistant", {
      question,
      route: route ?? null,
      ...champDomaine(domaine),
    }),
  /** A passage cited by the assistant: its page and zones, to frame it on the report. */
  passage: (rapportId: number, passageId: number) =>
    request<PassageRapport>(`/api/rapports/${rapportId}/passages/${passageId}`),
  historiqueValeurs: (rapportId: number) =>
    request<ChangementValeur[]>(`/api/rapports/${rapportId}/historique`),
  /** The user guide, as Markdown text. */
  guide: async () => {
    const response = await fetch("/api/aide/guide-utilisateur");
    if (!response.ok) throw await erreurDe(response);
    return response.text();
  },
};
