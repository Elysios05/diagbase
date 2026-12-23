// French labels shown on screen (same wording as the HTMX pages, diagbase/web/templating.py).
import type { Choix, Operateur, Role, Statut } from "./api/client";

export const STATUT_LABELS: Record<Statut, string> = {
  DISCOVERED: "Déposé",
  EXTRACTING: "Extraction en cours",
  EXTRACTED: "Extrait",
  PARSED: "Structuré",
  VALIDATED: "Validé",
  COMMITTED: "Versé",
  ARCHIVED: "Archivé",
  REVIEW_REQUIRED: "À revoir",
  REJECTED: "Rejeté",
  ERROR: "Erreur",
};

// Order of the status filters: the pipeline from deposit to archive, then the side exits.
export const STATUTS: Statut[] = [
  "DISCOVERED",
  "EXTRACTING",
  "EXTRACTED",
  "PARSED",
  "VALIDATED",
  "COMMITTED",
  "ARCHIVED",
  "REVIEW_REQUIRED",
  "REJECTED",
  "ERROR",
];

/** Colour family of a status badge (see `.badge-*` in styles.css). */
export function statutTone(statut: Statut): "signal" | "danger" | "muted" | "ok" | "neutral" {
  switch (statut) {
    case "REVIEW_REQUIRED":
      return "signal";
    case "ERROR":
      return "danger";
    case "REJECTED":
    case "ARCHIVED":
      return "muted";
    case "COMMITTED":
      return "ok";
    default:
      return "neutral";
  }
}

export const TYPE_LABELS: Record<string, string> = {
  DPE: "DPE",
  AMIANTE: "Amiante",
  PLOMB: "Plomb",
  ELECTRICITE: "Électricité",
  GAZ: "Gaz",
  TERMITES: "Termites",
  ERP: "ERP",
  CARREZ: "Carrez",
};

export const TYPE_BIEN_LABELS: Record<string, string> = {
  APPARTEMENT: "Appartement",
  MAISON: "Maison",
  LOCAL: "Local",
  IMMEUBLE: "Immeuble",
};

export function typeLabel(type: string | null): string {
  if (!type) return "—";
  return TYPE_LABELS[type] ?? type;
}

/** Pages of a bundle: "page 3" or "pages 3–5". */
export function pagesLabel(debut: number, fin: number): string {
  return debut === fin ? `page ${debut}` : `pages ${debut}–${fin}`;
}

/** "2026-12-05T14:03:00" -> "05/12/2026 14:03". */
export function frDate(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

/** "2024-03-12" -> "12/03/2024" (a day, without time). */
export function frJour(iso: string | null): string {
  if (!iso) return "—";
  const [annee, mois, jour] = iso.slice(0, 10).split("-");
  return annee && mois && jour ? `${jour}/${mois}/${annee}` : iso;
}

/** 12.5 -> "12,5" ; 30 -> "30" (at most 2 decimals, French comma). */
export function frNombre(n: number): string {
  return n.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
}

/** 1284 -> "1 284,00 €" (a credit note keeps its minus sign). */
export function frEuros(n: number): string {
  return n.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
}

/** File size for people: "820 ko", "3,4 Mo". */
export function formatTaille(octets: number): string {
  if (octets < 1024 * 1024) return `${Math.max(1, Math.round(octets / 1024))} ko`;
  const mo = octets / (1024 * 1024);
  return `${mo.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;
}

// Names of the extracted fields (same wording as the HTMX pages).
export const CHAMP_LABELS: Record<string, string> = {
  type_diagnostic: "Type de diagnostic",
  date_visite: "Date de visite",
  "bien.adresse": "Adresse",
  "bien.code_postal": "Code postal",
  "bien.ville": "Ville",
  "bien.lot": "Lot",
  "bien.type_bien": "Type de bien",
  "bien.annee_construction": "Année de construction",
  "bien.surface": "Surface",
  "bien.reference_cadastrale": "Référence cadastrale",
  "diagnostiqueur.raison_sociale": "Diagnostiqueur",
  "diagnostiqueur.numero_certification": "N° de certification",
  "diagnostiqueur.organisme_certificateur": "Organisme certificateur",
  "resultat.classe_energie": "Classe énergie",
  "resultat.classe_ges": "Classe GES",
  "resultat.consommation_energie": "Consommation",
  "resultat.emissions_ges": "Émissions de GES",
  "resultat.presence_amiante": "Amiante",
  "resultat.materiaux": "Matériaux",
  "resultat.concentration_max": "Concentration max.",
  "resultat.nombre_unites_diagnostiquees": "Unités diagnostiquées",
  "resultat.presence_plomb": "Plomb au-delà du seuil",
  "resultat.points_controle": "Points de contrôle",
  "resultat.presence_termites": "Termites",
};

// A verdict in a row of a list, named by the key of the row: "resultat.risques[R04].exposition"
// (same wording as the server, quality/libelles.py).
const LIGNE_LABELS: Record<string, (cle: string) => string> = {
  "points_controle.resultat": (cle) => `Résultat du point de contrôle ${cle}`,
  "materiaux.resultat": (cle) => `Résultat du matériau « ${cle} »`,
  "risques.exposition": (cle) => `Exposition au risque ${cle}`,
  "defaillances.gravite": (cle) => `Gravité de la défaillance ${cle}`,
};

export function champLabel(champ: string): string {
  const [, liste, cle, verdict] = /^resultat\.(\w+)\[([^\]]*)\]\.(\w+)$/.exec(champ) ?? [];
  const ligne = LIGNE_LABELS[`${liste}.${verdict}`];
  if (ligne && cle !== undefined) return ligne(cle);
  return CHAMP_LABELS[champ] ?? champ;
}

/** Any extracted value as short text: {valeur, unite} -> "64 m²", list -> "3 élément(s)". */
export function valeurTexte(valeur: unknown): string {
  if (valeur === null || valeur === undefined || valeur === "") return "—";
  if (typeof valeur === "boolean") return valeur ? "oui" : "non";
  if (typeof valeur === "number") return frNombre(valeur);
  if (Array.isArray(valeur)) return `${valeur.length} élément(s)`;
  if (typeof valeur === "object") {
    const { valeur: v, unite } = valeur as { valeur?: unknown; unite?: unknown };
    if (v !== undefined) return `${valeurTexte(v)}${typeof unite === "string" ? ` ${unite}` : ""}`;
    return JSON.stringify(valeur);
  }
  return String(valeur);
}

/** The four decisions on a disagreement (SPEC §6), same wording as the HTMX review screen.
 * `alias`: "remember the variant", offered only for fields that accept aliases. */
export const DECISIONS: { choix: Choix; libelle: string; aide: string; alias: boolean }[] = [
  {
    choix: "reference_alias",
    libelle: "Garder la référence et mémoriser la variante",
    aide: "Ce rapport et les suivants écrits de la même façon seront corrigés.",
    alias: true,
  },
  {
    choix: "reference",
    libelle: "Garder la référence, ici seulement",
    aide: "Erreur ponctuelle du document.",
    alias: false,
  },
  {
    choix: "ia_alias",
    libelle: "Garder le document et corriger la référence",
    aide: "La référence était mal écrite ; les rapports suivants en profitent.",
    alias: true,
  },
  {
    choix: "ia",
    libelle: "Garder le document, ici seulement",
    aide: "Le critère est neutralisé pour ce seul rapport.",
    alias: false,
  },
];

// Questions screen ------------------------------------------------------------------------

// Column headings come from the server (`libelle`, `libelles`): written by hand there.

/** Operators of the expert mode, in plain French (the server keeps its own codes). */
export const OPERATEUR_LABELS: Record<Operateur, string> = {
  "=": "est égal à",
  "!=": "est différent de",
  "<": "est inférieur à",
  "<=": "est inférieur ou égal à",
  ">": "est supérieur à",
  ">=": "est supérieur ou égal à",
  contient: "contient",
  commence_par: "commence par",
  est_vide: "est vide",
  n_est_pas_vide: "n'est pas vide",
  parmi: "est parmi (séparer par ;)",
};

/** Operators that need no value. */
export const SANS_VALEUR: Operateur[] = ["est_vide", "n_est_pas_vide"];

// Administration ----------------------------------------------------------------------------

/** Roles (SPEC §8); the server keeps its own codes. */
export const ROLE_LABELS: Record<Role, string> = {
  lecteur: "Lecteur",
  relecteur: "Relecteur",
  admin: "Administrateur",
};

/** A duration in minutes for people: "moins d'une minute", "12 min", "2 h 05". */
export function frDuree(minutes: number): string {
  if (minutes < 1) return "moins d'une minute";
  const total = Math.round(minutes);
  if (total < 60) return `${total} min`;
  const heures = Math.floor(total / 60);
  const reste = total % 60;
  return `${heures} h ${String(reste).padStart(2, "0")}`;
}

/** How long ago, from a number of seconds: "il y a 40 s", "il y a 3 min", "il y a 2 h 05". */
export function ilYA(secondes: number): string {
  if (secondes < 60) return `il y a ${Math.max(0, Math.round(secondes))} s`;
  return `il y a ${frDuree(secondes / 60)}`;
}
