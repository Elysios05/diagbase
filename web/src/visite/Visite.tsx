import { createContext, useContext, useEffect, useRef, useState } from "react";
import { useMoi } from "../useMoi";
import { etapesPourRole } from "./etapes";
import { dejaVue, marquerVue, navigateurAutomatise } from "./memoire";

type VisiteContexte = { lancer: () => void };

const Contexte = createContext<VisiteContexte>({ lancer: () => {} });

/** Lets a screen ("Mon compte") start the tour: `const { lancer } = useVisite()`. */
export function useVisite() {
  return useContext(Contexte);
}

/** Provides the tour to the whole app and shows it: by itself the first time a signed-in account
 *  opens the app in this browser, then whenever `lancer()` is called. */
export function VisiteProvider({ children }: { children: React.ReactNode }) {
  const moi = useMoi();
  const [manuelle, setManuelle] = useState(false); // started from "Mon compte"
  const [fermeePour, setFermeePour] = useState<string | null>(null); // account that closed it
  const login = moi.data?.authentifie ? moi.data.login : null;

  // Opens by itself once per account and browser (derived while rendering, no effect needed).
  const automatique =
    login !== null &&
    fermeePour !== login &&
    !navigateurAutomatise() &&
    !dejaVue(login);

  function fermer() {
    // Only an automatic opening is remembered: a tour started by hand leaves the preference alone.
    if (login && automatique) marquerVue(login, true);
    setFermeePour(login);
    setManuelle(false);
  }

  return (
    <Contexte.Provider value={{ lancer: () => setManuelle(true) }}>
      {children}
      {(manuelle || automatique) && moi.data?.authentifie && (
        <VisiteGuidee role={moi.data.role} onFermer={fermer} />
      )}
    </Contexte.Provider>
  );
}

/** The tour itself: a small dialog over a light backdrop. Keyboard: Tab stays inside, Escape closes. */
export function VisiteGuidee({
  role,
  onFermer,
}: {
  role: string;
  onFermer: () => void;
}) {
  const etapes = etapesPourRole(role);
  const [index, setIndex] = useState(0);
  const boite = useRef<HTMLDialogElement>(null);
  const etape = etapes[index];
  const derniere = index === etapes.length - 1;

  // Move the focus into the dialog, and give it back to where it was on close.
  useEffect(() => {
    const avant = document.activeElement as HTMLElement | null;
    boite.current?.focus();
    return () => avant?.focus?.();
  }, []);

  // Keyboard: Escape closes, Tab stays inside the dialog (it is modal).
  useEffect(() => {
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") {
        onFermer();
        return;
      }
      if (event.key !== "Tab" || !boite.current) return;
      const cibles = boite.current.querySelectorAll<HTMLElement>(
        "button:not(:disabled)",
      );
      const premiere = cibles[0];
      const derniereCible = cibles[cibles.length - 1];
      if (!premiere || !derniereCible) return;
      if (event.shiftKey && document.activeElement === premiere) {
        event.preventDefault();
        derniereCible.focus();
      } else if (!event.shiftKey && document.activeElement === derniereCible) {
        event.preventDefault();
        premiere.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onFermer]);

  if (!etape) return null;

  return (
    <div className="visite-fond">
      <dialog
        open
        ref={boite}
        className="visite"
        aria-modal="true"
        aria-labelledby="visite-titre"
        aria-describedby="visite-texte"
        tabIndex={-1}
      >
        <p className="visite-compteur">
          Étape {index + 1} sur {etapes.length}
        </p>
        <h2 id="visite-titre">{etape.titre}</h2>
        <p id="visite-texte">{etape.texte}</p>
        <div className="visite-actions">
          {derniere ? (
            <span />
          ) : (
            <button type="button" className="btn-link" onClick={onFermer}>
              Passer la visite
            </button>
          )}
          <span className="visite-boutons">
            {index > 0 && (
              <button
                type="button"
                className="btn"
                onClick={() => setIndex(index - 1)}
              >
                Précédent
              </button>
            )}
            {derniere ? (
              <button
                type="button"
                className="btn btn-primary"
                onClick={onFermer}
              >
                Terminer
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setIndex(index + 1)}
              >
                Suivant
              </button>
            )}
          </span>
        </div>
      </dialog>
    </div>
  );
}
