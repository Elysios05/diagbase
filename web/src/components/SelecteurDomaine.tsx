import { visuelDe } from "../accueil/visuels";
import { useDomaine, useDomaines } from "../domaine";

/** Header selector: « Tous » or one domain, whose labels come from the API. Every screen
 *  follows the choice (the domain is part of their query keys); it is remembered in this
 *  browser. The icon and the accent colour change with the domain (issue #226). */
export function SelecteurDomaine() {
  const { domaine, choisir } = useDomaine();
  const domaines = useDomaines();
  // Nothing to choose from while the list is loading or if it failed: « Tous » applies.
  if (!domaines.data) return null;

  return (
    <label className="selecteur-domaine" data-aide="domaine">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={visuelDe(domaine).icone} />
      </svg>
      {/* Read by screen readers; the icon says it on screen. */}
      <span className="sr-only">Domaine</span>
      <select value={domaine ?? ""} onChange={(e) => choisir(e.target.value || null)}>
        <option value="">Tous</option>
        {domaines.data.domaines.map((d) => (
          <option key={d.code} value={d.code}>
            {d.libelle}
          </option>
        ))}
      </select>
    </label>
  );
}
