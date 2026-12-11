import { useEffect, useRef, useSyncExternalStore } from "react";
import { useLocation } from "react-router";
import { aidePour, LIEN_GUIDE } from "./index";
import type { EtapeAide } from "./types";

export const PANNEAU_ID = "aide-panneau";
const SURBRILLANCE = "aide-surbrillance";

/** The "?" button of the header. `aria-controls` names the panel, which is always in the page
 *  (hidden when closed), so screen readers can follow the link. */
export function BoutonAide({
  ouvert,
  onClick,
  ref,
}: {
  ouvert: boolean;
  onClick: () => void;
  ref: React.Ref<HTMLButtonElement>;
}) {
  return (
    <button
      ref={ref}
      type="button"
      className="aide-bouton"
      aria-expanded={ouvert}
      aria-controls={PANNEAU_ID}
      aria-keyshortcuts="?"
      aria-label="Aide sur cet écran"
      title="Aide sur cet écran (touche ?)"
      onClick={onClick}
    >
      ?
    </button>
  );
}

/** Keyboard shortcut: "?" opens or closes the help, except while typing in a field. */
export function useRaccourciAide(basculer: () => void) {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "?" || event.ctrlKey || event.metaKey || event.altKey) return;
      if (enSaisie(event.target)) return;
      event.preventDefault();
      basculer();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [basculer]);
}

function enSaisie(cible: EventTarget | null): boolean {
  if (!(cible instanceof HTMLElement)) return false;
  return (
    cible.isContentEditable ||
    cible instanceof HTMLInputElement ||
    cible instanceof HTMLTextAreaElement ||
    cible instanceof HTMLSelectElement
  );
}

/** Side panel with the help of the current screen. Not a modal: the screen stays visible and
 *  usable. It stays in the page when closed (`hidden`), so it reopens where it was. */
export function PanneauAide({ ouvert, onFermer }: { ouvert: boolean; onFermer: () => void }) {
  const { pathname } = useLocation();
  const aide = aidePour(pathname);
  const titre = useRef<HTMLHeadingElement>(null);

  // On opening, the focus goes to the panel title (the reader announces it).
  useEffect(() => {
    if (ouvert) titre.current?.focus();
  }, [ouvert]);

  // Escape closes the panel, unless a component already used the key (a suggestion list…).
  useEffect(() => {
    if (!ouvert) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !event.defaultPrevented) onFermer();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [ouvert, onFermer]);

  return (
    <aside
      id={PANNEAU_ID}
      className="aide-panneau"
      aria-labelledby="aide-titre"
      hidden={!ouvert}
    >
      <div className="aide-entete">
        <h2 id="aide-titre" ref={titre} tabIndex={-1}>
          <span className="aide-surtitre">Aide</span>
          {aide ? aide.titre : "Cet écran"}
        </h2>
        <button type="button" className="aide-fermer" onClick={onFermer}>
          Fermer
        </button>
      </div>
      <div className="aide-corps">
        {aide ? (
          <>
            <p>{aide.intro}</p>
            {/* key: another screen starts with fresh steps (no highlight left over). */}
            {ouvert && <Etapes key={pathname} etapes={aide.etapes} />}
            {aide.fonctions.length > 0 && (
              <>
                <h3>Ce que fait cet écran</h3>
                <ul>
                  {aide.fonctions.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              </>
            )}
            {aide.avertissement && (
              <p className="aide-avertissement" role="note">
                <strong>Attention : </strong>
                {aide.avertissement}
              </p>
            )}
            <h3>Questions fréquentes</h3>
            {aide.faq.map((q) => (
              <details key={q.question} className="aide-faq">
                <summary>{q.question}</summary>
                <p>{q.reponse}</p>
              </details>
            ))}
          </>
        ) : (
          <p>Aucune aide pour cet écran.</p>
        )}
      </div>
      <p className="aide-pied">
        Cette aide ne répond pas à votre question ?{" "}
        <a href={LIEN_GUIDE} target="_blank" rel="noreferrer">
          Consulter le guide utilisateur
        </a>
      </p>
    </aside>
  );
}

/** The element a step describes, if it is shown: same value in its `data-aide` attribute. */
function trouverCible(cible: string): HTMLElement | null {
  const element = document.querySelector<HTMLElement>(`[data-aide="${cible}"]`);
  if (!element) return null;
  // checkVisibility() (recent browsers only) is false for an element hidden by CSS, such as the
  // content of a closed <details>. Where it is missing, being in the page is enough.
  if (typeof element.checkVisibility === "function" && !element.checkVisibility()) return null;
  return element;
}

function eteindre() {
  for (const element of document.querySelectorAll(`.${SURBRILLANCE}`)) {
    element.classList.remove(SURBRILLANCE);
  }
}

/** Which steps describe an element that is not shown, as a string such as "0010" (a string:
 *  React compares it with ===, so an unchanged answer causes no new render). */
function absentes(etapes: EtapeAide[]): string {
  return etapes.map((e) => (e.cible && !trouverCible(e.cible) ? "1" : "0")).join("");
}

/** Calls `avertir` whenever the page changes (data loaded, section opened…). */
function observerLaPage(avertir: () => void) {
  const observateur = new MutationObserver(avertir);
  observateur.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["open", "hidden"],
  });
  return () => observateur.disconnect();
}

/** The numbered steps. Hovering a step, reaching it with Tab or tapping it highlights the
 *  element it describes; a step whose element is not shown says so. */
function Etapes({ etapes }: { etapes: EtapeAide[] }) {
  // The screen's elements are outside this component: for React, the page is an "external
  // store". useSyncExternalStore reads it again whenever the page changes, so a section that
  // appears once its data is loaded stops being announced as missing.
  const cachees = useSyncExternalStore(observerLaPage, () => absentes(etapes));

  // Panel closed or another screen: nothing stays highlighted.
  useEffect(() => eteindre, []);

  function allumer(index: number) {
    eteindre();
    const cible = etapes[index]?.cible;
    const element = cible ? trouverCible(cible) : null;
    if (!element) return;
    // The element belongs to the screen, not to this component: we set a CSS class on it
    // directly (and remove it in eteindre) instead of passing state to every screen.
    element.classList.add(SURBRILLANCE);
    const calme = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    // scrollIntoView is missing in the test DOM.
    element.scrollIntoView?.({ block: "nearest", behavior: calme ? "auto" : "smooth" });
  }

  return (
    <ol className="aide-etapes">
      {etapes.map((etape, i) => (
        <li key={etape.texte}>
          <button
            type="button"
            className="aide-etape"
            onMouseEnter={() => allumer(i)}
            onMouseLeave={eteindre}
            onFocus={() => allumer(i)}
            onBlur={eteindre}
            onClick={() => allumer(i)}
            aria-describedby={cachees[i] === "1" ? `aide-absente-${i}` : undefined}
          >
            {etape.texte}
          </button>
          {cachees[i] === "1" && (
            <span id={`aide-absente-${i}`} className="aide-absente">
              {etape.siAbsente ?? "Cet élément n'est pas affiché pour le moment."}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}
