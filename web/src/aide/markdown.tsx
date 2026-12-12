// A small Markdown renderer for the user guide (issue #156): headings, paragraphs, lists,
// tables, quotes, code, bold, italics, links, images and <kbd>. Everything becomes React
// elements: no HTML from the text is ever injected into the page.
import type { ReactNode } from "react";

export type Bloc =
  | { genre: "titre"; niveau: number; texte: string; ancre: string | null }
  | { genre: "paragraphe"; texte: string }
  | { genre: "liste"; ordonnee: boolean; debut: number; items: string[] }
  | { genre: "tableau"; entetes: string[]; lignes: string[][] }
  | { genre: "code"; texte: string }
  | { genre: "citation"; texte: string }
  | { genre: "separateur" };

const TITRE = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const CLOTURE = /^\s*(```|~~~)/;
const PUCE = /^\s*([-*+]|(\d+)[.)])\s+(.*)$/;
const SEPARATEUR_TABLEAU = /^\|?[\s:|-]+\|?$/;

/** Text of a heading without its Markdown: as the server cleans it before making the anchor. */
export function titreNettoye(titre: string): string {
  return titre
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`]+/g, "")
    .trim();
}

/** GitHub-style anchor, the same as `ancre()` in diagbase/assistant/guide.py: lower case,
 *  punctuation removed (accents kept), each space becomes a hyphen. */
export function ancre(titre: string): string {
  return titre
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_\- ]/gu, "")
    .replaceAll(" ", "-");
}

function cellules(ligne: string): string[] {
  return ligne
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

/** Cuts the Markdown into blocks. Only `##` and `###` headings get an anchor, numbered like
 *  the server does (a second "Exporter" becomes "exporter-1"). */
export function decouper(markdown: string): Bloc[] {
  const lignes = markdown.split(/\r?\n/);
  const L = (k: number): string => lignes[k] ?? ""; // past the end: an empty line
  const blocs: Bloc[] = [];
  const vues = new Map<string, number>();
  let i = 0;

  while (i < lignes.length) {
    const ligne = L(i);

    if (CLOTURE.test(ligne)) {
      const code: string[] = [];
      i++;
      while (i < lignes.length && !CLOTURE.test(L(i))) code.push(L(i++));
      i++; // closing fence
      blocs.push({ genre: "code", texte: code.join("\n") });
      continue;
    }
    if (!ligne.trim()) {
      i++;
      continue;
    }
    const titre = TITRE.exec(ligne);
    if (titre) {
      const niveau = (titre[1] ?? "").length;
      const brut = titre[2] ?? "";
      const texte = titreNettoye(brut);
      let id: string | null = null;
      if (niveau === 2 || niveau === 3) {
        const base = ancre(texte);
        const n = vues.get(base) ?? 0;
        vues.set(base, n + 1);
        id = n === 0 ? base : `${base}-${n}`;
      }
      blocs.push({ genre: "titre", niveau, texte: brut, ancre: id });
      i++;
      continue;
    }
    if (/^(-{3,}|\*{3,})\s*$/.test(ligne.trim())) {
      blocs.push({ genre: "separateur" });
      i++;
      continue;
    }
    if (ligne.trim().startsWith("|")) {
      const rangees: string[][] = [];
      while (i < lignes.length && L(i).trim().startsWith("|")) {
        if (!SEPARATEUR_TABLEAU.test(L(i).trim())) rangees.push(cellules(L(i)));
        i++;
      }
      blocs.push({ genre: "tableau", entetes: rangees[0] ?? [], lignes: rangees.slice(1) });
      continue;
    }
    if (ligne.startsWith(">")) {
      const cite: string[] = [];
      while (i < lignes.length && L(i).startsWith(">")) {
        cite.push(L(i).replace(/^>\s?/, ""));
        i++;
      }
      blocs.push({ genre: "citation", texte: cite.join(" ") });
      continue;
    }
    const puce = PUCE.exec(ligne);
    if (puce) {
      const ordonnee = puce[2] !== undefined;
      const items: string[] = [];
      // An indented line that is not a new item continues the item above.
      while (i < lignes.length) {
        const p = PUCE.exec(L(i));
        if (p && (p[2] !== undefined) === ordonnee) items.push(p[3] ?? "");
        else if (!p && /^\s+\S/.test(L(i)) && items.length > 0) {
          items[items.length - 1] += " " + L(i).trim();
        } else break;
        i++;
      }
      blocs.push({ genre: "liste", ordonnee, debut: ordonnee ? Number(puce[2]) : 1, items });
      continue;
    }
    const para: string[] = [];
    while (
      i < lignes.length &&
      L(i).trim() &&
      !TITRE.test(L(i)) &&
      !CLOTURE.test(L(i)) &&
      !PUCE.test(L(i)) &&
      !L(i).trim().startsWith("|") &&
      !L(i).startsWith(">")
    ) {
      para.push(L(i).trim());
      i++;
    }
    blocs.push({ genre: "paragraphe", texte: para.join(" ") });
  }
  return blocs;
}

/** Where a screenshot of the guide is served (the guide links them as "captures/…"). */
export function imageUrl(src: string): string {
  if (/^https?:\/\//.test(src)) return src;
  return `/api/aide/images/${src.replace(/^\.?\/?(docs\/)?captures\//, "")}`;
}

// One alternative per inline element, tried from left to right.
const EN_LIGNE =
  /`([^`]+)`|!\[([^\]]*)\]\(([^)\s]+)\)|\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|<kbd>([^<]*)<\/kbd>|\*([^*\s][^*]*?)\*/g;

/** Inline Markdown as React nodes. */
export function enLigne(texte: string): ReactNode[] {
  const out: ReactNode[] = [];
  let dernier = 0;
  for (const m of texte.matchAll(EN_LIGNE)) {
    const debut = m.index;
    if (debut > dernier) out.push(texte.slice(dernier, debut));
    const cle = debut;
    const [, code, alt, src, lien, href, gras, kbd, italique] = m;
    if (code !== undefined) out.push(<code key={cle}>{code}</code>);
    else if (src !== undefined) {
      out.push(<img key={cle} src={imageUrl(src)} alt={alt ?? ""} loading="lazy" />);
    } else if (href !== undefined) out.push(<Lien key={cle} href={href} texte={lien ?? ""} />);
    else if (gras !== undefined) out.push(<strong key={cle}>{enLigne(gras)}</strong>);
    else if (kbd !== undefined) out.push(<kbd key={cle}>{kbd}</kbd>);
    else if (italique !== undefined) out.push(<em key={cle}>{enLigne(italique)}</em>);
    dernier = debut + m[0].length;
  }
  if (dernier < texte.length) out.push(texte.slice(dernier));
  return out;
}

function Lien({ href, texte }: { href: string; texte: string }) {
  if (/^https?:\/\//.test(href)) {
    return (
      <a href={href} target="_blank" rel="noreferrer">
        {enLigne(texte)}
      </a>
    );
  }
  // "#anchor" stays on the page; anything else (a file of the repository) is not reachable
  // from the application: the text alone is shown.
  if (href.startsWith("#")) return <a href={href}>{enLigne(texte)}</a>;
  return <>{enLigne(texte)}</>;
}

function Titre({ niveau, id, children }: { niveau: number; id?: string; children: ReactNode }) {
  // The page has its own <h1> (the guide's title): any other "#" heading becomes an <h2>.
  // tabIndex -1: a heading reached by a link can take the focus (screen readers read on).
  const props = { id, tabIndex: id ? -1 : undefined };
  const n = Math.max(niveau, 2);
  if (n === 2) return <h2 {...props}>{children}</h2>;
  if (n === 3) return <h3 {...props}>{children}</h3>;
  if (n === 4) return <h4 {...props}>{children}</h4>;
  if (n === 5) return <h5 {...props}>{children}</h5>;
  return <h6 {...props}>{children}</h6>;
}

/** Renders one block. */
function RenduBloc({ bloc }: { bloc: Bloc }) {
  switch (bloc.genre) {
    case "titre":
      return (
        <Titre niveau={bloc.niveau} id={bloc.ancre ?? undefined}>
          {enLigne(bloc.texte)}
        </Titre>
      );
    case "paragraphe":
      return <p>{enLigne(bloc.texte)}</p>;
    case "liste": {
      const items = bloc.items.map((item, i) => <li key={i}>{enLigne(item)}</li>);
      return bloc.ordonnee ? <ol start={bloc.debut}>{items}</ol> : <ul>{items}</ul>;
    }
    case "tableau":
      return (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                {bloc.entetes.map((c, i) => (
                  <th key={i}>{enLigne(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {bloc.lignes.map((ligne, i) => (
                <tr key={i}>
                  {ligne.map((c, j) => (
                    <td key={j}>{enLigne(c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "code":
      return (
        <pre>
          <code>{bloc.texte}</code>
        </pre>
      );
    case "citation":
      return <blockquote>{enLigne(bloc.texte)}</blockquote>;
    case "separateur":
      return <hr />;
  }
}

/** The whole Markdown document, rendered. */
export function Markdown({ blocs }: { blocs: Bloc[] }) {
  return (
    <>
      {blocs.map((b, i) => (
        <RenduBloc key={i} bloc={b} />
      ))}
    </>
  );
}
