// The domain chosen in the header (« Tous », Immobilier, Factures…): every screen reads it
// with useDomaine() and sends it to the API (`?domaine=`). Decision of Alexandre (11 Dec):
// one global selector, remembered in this browser.
import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";
import { api, type DomaineInfo } from "./api/client";
import { typeLabel } from "./labels";

/** The real estate domain: the only one with duplicates and merges (docs/domaines.md §5). */
export const IMMOBILIER = "immobilier";

const CLE = "diagbase.domaine";

// localStorage can be unavailable (private mode, blocked): every access is protected, and in
// that case the choice simply lasts until the page is reloaded.
function lireChoix(): string | null {
  try {
    return window.localStorage.getItem(CLE) || null;
  } catch {
    return null;
  }
}

function enregistrerChoix(domaine: string | null): void {
  try {
    if (domaine) window.localStorage.setItem(CLE, domaine);
    else window.localStorage.removeItem(CLE);
  } catch {
    // nothing to do: the choice is not remembered
  }
}

type ChoixDomaine = {
  /** Code of the chosen domain, or null for « Tous » (every domain, as before the choice). */
  domaine: string | null;
  choisir: (domaine: string | null) => void;
};

// Outside the provider (screens tested alone): « Tous », and choosing does nothing.
const DomaineContext = createContext<ChoixDomaine>({ domaine: null, choisir: () => {} });

/** Holds the chosen domain for the whole app (placed in the page frame). */
export function DomaineProvider({ children }: { children: ReactNode }) {
  const [choix, setChoix] = useState<string | null>(lireChoix);
  const domaines = useDomaines();
  function choisir(domaine: string | null) {
    setChoix(domaine);
    enregistrerChoix(domaine);
  }
  // A remembered code the server no longer knows (domain removed) counts as « Tous ».
  const inconnu = domaines.data !== undefined && !domaineDe(domaines.data.domaines, choix);
  const domaine = inconnu ? null : choix;
  return <DomaineContext value={{ domaine, choisir }}>{children}</DomaineContext>;
}

/** The chosen domain (null = « Tous ») and the function to change it. */
export function useDomaine(): ChoixDomaine {
  return useContext(DomaineContext);
}

/** The domains, their labels and their document types, from `GET /api/domaines`. */
export function useDomaines() {
  return useQuery({ queryKey: ["domaines"], queryFn: api.domaines, staleTime: 60_000 });
}

/** Short label of a document type read from the API (« Facture », « DPE »); the fixed real
 *  estate labels while the list is loading or if it failed. */
export function useLibelleType(): (type: string | null) => string {
  const domaines = useDomaines();
  const libelles = new Map<string, string>();
  for (const d of domaines.data?.domaines ?? []) {
    for (const t of d.types) libelles.set(t.code, t.libelle_court);
  }
  return (type) => (type && libelles.get(type)) || typeLabel(type);
}

/** The domain of a code, or undefined (« Tous », or a list not loaded yet). */
export function domaineDe(
  domaines: DomaineInfo[] | undefined,
  code: string | null,
): DomaineInfo | undefined {
  return domaines?.find((d) => d.code === code);
}
