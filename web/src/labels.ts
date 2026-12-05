// French labels shown on screen (same wording as the HTMX pages, diagbase/web/templating.py).
import type { Statut } from "./api/client";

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

export function typeLabel(type: string | null): string {
  if (!type) return "—";
  return TYPE_LABELS[type] ?? type;
}

/** "2026-12-05T14:03:00" -> "05/12/2026 14:03". */
export function frDate(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}
