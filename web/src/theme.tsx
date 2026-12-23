// Light or dark theme (issue #226). By default the app follows the system setting
// (`prefers-color-scheme`); once the user presses the button, the choice is remembered in
// this browser and wins over the system.
import { useState, useSyncExternalStore } from "react";

export type Theme = "clair" | "sombre";

const CLE = "diagbase.theme";
const REQUETE_SOMBRE = "(prefers-color-scheme: dark)";

// localStorage can be unavailable (private mode, blocked): every access is protected, and in
// that case the choice simply lasts until the page is reloaded.
function lireChoix(): Theme | null {
  try {
    const valeur = window.localStorage.getItem(CLE);
    return valeur === "clair" || valeur === "sombre" ? valeur : null;
  } catch {
    return null;
  }
}

function enregistrerChoix(theme: Theme): void {
  try {
    window.localStorage.setItem(CLE, theme);
  } catch {
    // nothing to do: the choice is not remembered
  }
}

// The system setting is an "external store": useSyncExternalStore reads it and re-renders
// when it changes (the user switches their computer to dark mode while the page is open).
// matchMedia does not exist everywhere (jsdom in the tests): light theme then.
function abonner(prevenir: () => void): () => void {
  const media = window.matchMedia?.(REQUETE_SOMBRE);
  media?.addEventListener("change", prevenir);
  return () => media?.removeEventListener("change", prevenir);
}

function systemeSombre(): boolean {
  return window.matchMedia?.(REQUETE_SOMBRE).matches ?? false;
}

/** The theme to display and the function that switches it (and remembers the choice). */
export function useTheme(): { theme: Theme; basculer: () => void } {
  const [choix, setChoix] = useState<Theme | null>(lireChoix);
  const sombre = useSyncExternalStore(abonner, systemeSombre, () => false);
  const theme: Theme = choix ?? (sombre ? "sombre" : "clair");

  function basculer() {
    const suivant: Theme = theme === "sombre" ? "clair" : "sombre";
    setChoix(suivant);
    enregistrerChoix(suivant);
  }
  return { theme, basculer };
}

/** Header button: a sun in dark mode (go back to light), a moon in light mode. */
export function BoutonTheme({ theme, onClick }: { theme: Theme; onClick: () => void }) {
  const sombre = theme === "sombre";
  return (
    <button
      type="button"
      className="bouton-icone"
      onClick={onClick}
      aria-label={sombre ? "Passer en mode clair" : "Passer en mode sombre"}
      title={sombre ? "Passer en mode clair" : "Passer en mode sombre"}
    >
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
        {sombre ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </>
        ) : (
          <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />
        )}
      </svg>
    </button>
  );
}
