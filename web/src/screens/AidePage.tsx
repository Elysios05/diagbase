import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { Link, useLocation } from "react-router";
import { api } from "../api/client";
import { decouper, enLigne, Markdown, type Bloc } from "../aide/markdown";

/** The user guide, rendered (issue #156). The assistant links to its sections as
 *  `/aide#<ancre>`: the headings carry the same anchors. Public, like the guide itself. */
export function AidePage() {
  const guide = useQuery({ queryKey: ["guide"], queryFn: api.guide, staleTime: 60_000 });
  const blocs = useMemo(() => (guide.data ? decouper(guide.data) : []), [guide.data]);
  const { hash } = useLocation();

  // The browser only scrolls to "#…" when the page loads: here the text arrives later, and a
  // link from the assistant changes the hash without reloading. Scroll once both are there.
  useEffect(() => {
    if (!hash || blocs.length === 0) return;
    const cible = document.getElementById(decodeURIComponent(hash.slice(1)));
    cible?.scrollIntoView?.({ block: "start" });
    cible?.focus({ preventScroll: true });
  }, [hash, blocs]);

  if (guide.isPending) return <p className="hint">Chargement du guide…</p>;
  if (guide.isError) {
    return (
      <p role="alert" className="alert">
        {guide.error.message}
      </p>
    );
  }
  // The guide's own title (# …) becomes the page title.
  const [premier, ...reste] = blocs;
  const titre = premier?.genre === "titre" && premier.niveau === 1 ? premier.texte : null;
  const corps = titre ? reste : blocs;
  return (
    <>
      <h1>{titre ? enLigne(titre) : "Guide utilisateur"}</h1>
      <p className="hint">
        Une question précise ? <Link to="/assistant">Demandez à l'assistant</Link> : il cherche
        dans ce guide et dans les documents.
      </p>
      <div className="guide">
        <Sommaire blocs={corps} />
        <article className="panel guide-texte" data-aide="guide-texte">
          <Markdown blocs={corps} />
        </article>
      </div>
    </>
  );
}

/** Links to the main sections (## headings). */
function Sommaire({ blocs }: { blocs: Bloc[] }) {
  const sections = blocs.filter(
    (b): b is Extract<Bloc, { genre: "titre" }> =>
      b.genre === "titre" && b.niveau === 2 && b.ancre !== null,
  );
  return (
    <nav className="panel guide-sommaire" aria-label="Sommaire du guide" data-aide="guide-sommaire">
      <h2>Sommaire</h2>
      <ul>
        {sections.map((s) => (
          <li key={s.ancre}>
            {/* Link (not <a>): the router updates the hash and the effect above scrolls. */}
            <Link to={{ hash: `#${s.ancre}` }}>{enLigne(s.texte)}</Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
