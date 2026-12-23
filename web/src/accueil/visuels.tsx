// What changes from one domain to another on the home page (issue #226, mock-ups validated by
// Alexandre on 23 Dec): words, call to action, icon and background illustration. The colours
// live in styles.css (`[data-domaine="…"]`), so that every screen follows them.
import type { ReactNode } from "react";

export type VisuelDomaine = {
  /** Plural noun used in the headline: « 7 factures attendent votre décision ». */
  documents: string;
  /** Same noun, singular (« 1 facture attend votre décision »). */
  document: string;
  /** Sentence under the headline. */
  intro: string;
  /** Label of the button that opens the upload screen. */
  deposer: string;
  /** Path of the icon drawn next to the domain selector (24×24 grid). */
  icone: string;
  illustration: ReactNode;
};

/** « Tous » and any domain the interface does not know yet. */
const TOUS: VisuelDomaine = {
  documents: "documents",
  document: "document",
  intro:
    "Chaque valeur est lue dans le document, vérifiée par la règle de son type et encadrée dans la page : rien n'est corrigé sans vous.",
  deposer: "Déposer des documents",
  icone: "M7 3h7l4 4v14H7zM10 11h5M10 15h5",
  illustration: <IllustrationDocuments />,
};

const VISUELS: Record<string, VisuelDomaine> = {
  immobilier: {
    documents: "diagnostics",
    document: "diagnostic",
    intro:
      "DPE, amiante, plomb, électricité, gaz, termites, ERP et Carrez : chaque résultat est lu dans le rapport, vérifié par la règle du type et daté par sa validité.",
    deposer: "Déposer des diagnostics",
    icone: "M3 11l9-7 9 7M5 10v10h14V10M10 20v-6h4v6",
    illustration: <IllustrationImmobilier />,
  },
  factures: {
    documents: "factures",
    document: "facture",
    intro:
      "Totaux incohérents, taux de TVA inconnu ou fournisseur à rapprocher. Chaque écart est encadré dans la page : rien n'est corrigé sans vous.",
    deposer: "Déposer des factures",
    icone: "M6 3h9l3 3v15H6zM9 9h6M9 13h6M9 17h4",
    illustration: <IllustrationFactures />,
  },
  baux: {
    documents: "baux",
    document: "bail",
    intro:
      "Loyer, charges, dépôt de garantie, durée et locataires : chaque clause est lue dans le bail et vérifiée par la règle de son type.",
    deposer: "Déposer des baux",
    icone: "M14 4a6 6 0 1 1-4.2 10.2L4 20v-3h3v-3h3l1.8-1.8A6 6 0 0 1 14 4zM16 8h.01",
    illustration: <IllustrationBaux />,
  },
  controle_technique: {
    documents: "contrôles",
    document: "contrôle",
    intro:
      "Véhicule, kilométrage, défaillances et contre-visite : chaque résultat est lu dans le procès-verbal et daté par sa validité.",
    deposer: "Déposer des contrôles",
    icone: "M5 16l1.5-5h11l1.5 5M4 16h16v3H4zM7 19v2M17 19v2M8 13.5h.01M16 13.5h.01",
    illustration: <IllustrationControle />,
  },
};

/** The words and pictures of a domain (null = « Tous »). */
export function visuelDe(domaine: string | null): VisuelDomaine {
  return (domaine && VISUELS[domaine]) || TOUS;
}

// --- Background illustrations -----------------------------------------------------------
// Original, sober drawings (no external image). Colours come from CSS classes, so they follow
// the domain's accent and the light / dark theme: `illu-fond` (paper grid), `illu-feuille`
// (sheets), `illu-trait` (accent strokes), `illu-tache` (soft accent disc).

/** Common frame: grid, accent disc, then the domain's drawing on the right-hand side. */
function Cadre({ children }: { children: ReactNode }) {
  return (
    <svg
      className="illustration"
      viewBox="0 0 1200 420"
      preserveAspectRatio="xMaxYMid slice"
      aria-hidden="true"
    >
      <g className="illu-grille">
        <path d="M0 70h1200M0 140h1200M0 210h1200M0 280h1200M0 350h1200" />
        <path d="M100 0v420M200 0v420M300 0v420M400 0v420M500 0v420M600 0v420M700 0v420M800 0v420M900 0v420M1000 0v420M1100 0v420" />
      </g>
      <circle className="illu-tache" cx="140" cy="400" r="170" />
      <g className="illu-dessin">{children}</g>
    </svg>
  );
}

function IllustrationDocuments() {
  return (
    <Cadre>
      <g className="illu-feuille">
        <rect x="830" y="70" width="190" height="250" rx="12" transform="rotate(-7 925 195)" />
        <rect x="900" y="95" width="190" height="250" rx="12" transform="rotate(4 995 220)" />
      </g>
      <g className="illu-ligne" transform="rotate(4 995 220)">
        <path d="M930 150h120M930 180h130M930 210h90" />
      </g>
      <circle className="illu-pastille" cx="1110" cy="100" r="30" />
      <path className="illu-trait" d="M1096 100l10 10 18-20" />
    </Cadre>
  );
}

function IllustrationFactures() {
  return (
    <Cadre>
      <g className="illu-feuille">
        <rect x="820" y="60" width="200" height="270" rx="12" transform="rotate(-8 920 195)" />
        <rect x="895" y="90" width="200" height="270" rx="12" transform="rotate(5 995 225)" />
      </g>
      <g className="illu-ligne" transform="rotate(5 995 225)">
        <path d="M925 140h120M925 168h140M925 196h90" />
      </g>
      {/* The framed value: the gap the review will show in the page. */}
      <rect className="illu-ecart" x="945" y="262" width="135" height="50" rx="9"
        transform="rotate(5 995 225)" />
      <circle className="illu-pastille" cx="1120" cy="100" r="32" />
      <path className="illu-trait" d="M1105 100l10 11 19-21" />
    </Cadre>
  );
}

function IllustrationImmobilier() {
  // Energy classes A to G: the regulatory colours of the label, as in the mock-up.
  const classes: [string, string, number][] = [
    ["A", "#2c7349", 44],
    ["C", "#7aa23a", 60],
    ["E", "#d9a21b", 76],
    ["F", "#c2521b", 92],
    ["G", "#9d2b2b", 104],
  ];
  return (
    <Cadre>
      <path className="illu-trait" d="M800 210l110-85 110 85" />
      <rect className="illu-feuille" x="822" y="200" width="176" height="120" rx="6" />
      <rect className="illu-pastille" x="888" y="254" width="44" height="66" rx="4" />
      <rect className="illu-pastille" x="842" y="226" width="32" height="28" rx="3" />
      <rect className="illu-pastille" x="946" y="226" width="32" height="28" rx="3" />
      {classes.map(([lettre, couleur, largeur], i) => (
        <g key={lettre}>
          <rect x="1050" y={140 + i * 26} width={largeur} height="20" rx="4" fill={couleur} />
          <text x="1058" y={155 + i * 26} className="illu-lettre">
            {lettre}
          </text>
        </g>
      ))}
    </Cadre>
  );
}

function IllustrationBaux() {
  return (
    <Cadre>
      <g className="illu-feuille">
        <rect x="840" y="70" width="200" height="260" rx="12" transform="rotate(-5 940 200)" />
      </g>
      <g className="illu-ligne" transform="rotate(-5 940 200)">
        <path d="M870 120h130M870 150h140M870 180h110M870 210h130" />
        <path d="M880 290c20-18 34 12 54-6s30 10 46-2" />
      </g>
      {/* A key: the lease. */}
      <circle className="illu-pastille" cx="1100" cy="150" r="40" />
      <circle className="illu-trait" cx="1100" cy="150" r="14" />
      <path className="illu-trait" d="M1090 188l-40 80M1062 244l18 9M1070 228l14 7" />
    </Cadre>
  );
}

function IllustrationControle() {
  return (
    <Cadre>
      {/* A car seen from the front, and the gauge of the inspection. */}
      <g className="illu-trait">
        <path d="M830 260l22-70h176l22 70" />
        <rect x="815" y="260" width="250" height="44" rx="10" />
        <path d="M850 304v26M1030 304v26" />
        <circle cx="862" cy="282" r="8" />
        <circle cx="1018" cy="282" r="8" />
      </g>
      <circle className="illu-pastille" cx="1110" cy="120" r="44" />
      <path className="illu-trait" d="M1080 132a32 32 0 0 1 60 0M1110 132l16-22" />
    </Cadre>
  );
}
