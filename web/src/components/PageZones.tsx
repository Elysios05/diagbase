// A page of the PDF with the zone of the chosen value framed, and the fields sorted by
// confidence (#105). The server renders the page as an image; the zones (in PDF points)
// are drawn over it in percentages, so they follow the image whatever its displayed size.
import { useCallback, useState } from "react";
import {
  pageUrl,
  type ChampDeuxLectures,
  type ConfianceChamp,
  type Lecture,
  type NiveauConfiance,
  type Zone,
} from "../api/client";
import { valeurTexte } from "../labels";
import { LienDocument } from "./Document";

/** The word shown next to the colour: the level is never told by the colour alone. */
export const NIVEAUX: Record<NiveauConfiance, { libelle: string; ton: string }> = {
  douteuse: { libelle: "Douteuse", ton: "danger" },
  a_verifier: { libelle: "À vérifier", ton: "signal" },
  sure: { libelle: "Sûre", ton: "ok" },
};
const ORDRE: NiveauConfiance[] = ["douteuse", "a_verifier", "sure"];

/** Zones by field path; null = the values were not located (nothing can be "not found"). */
export type Positions = Record<string, Zone[]> | null;
export type Confiances = Record<string, ConfianceChamp>;

/** The chosen field and the page shown, shared by the list and the page.
 * Until the reviewer clicks, the first field of the list (the most doubtful) is chosen and
 * its page shown. `rapportId`: on another report ("Rapport suivant" keeps the screen), start
 * again from that default. `clic`: the reviewer chose, so the frame may be scrolled to. */
export function useZoneChoisie(
  rapportId: number,
  positions: Positions | undefined,
  confiances: Confiances | undefined,
  /** Page asked in the address by a passage link (#156): shown first, and no field is chosen
   *  by default (the passage is what the user came for). */
  pageDemandee: number | null = null,
  /** Fields whose two readings differ (#225): the first one is chosen by default, before the
   *  most doubtful field, since the reviewer has to settle it. */
  lectures: ChampDeuxLectures[] = [],
) {
  const [etat, setEtat] = useState({
    rapportId,
    champ: null as string | null, // null = the default (first of the list)
    page: null as number | null, // null = the page of the chosen field
    clic: false,
  });
  // Adjusting state while rendering when an input changes (React docs, "You might not
  // need an effect"): the stale choice is never shown.
  if (etat.rapportId !== rapportId) {
    setEtat({ rapportId, champ: null, page: null, clic: false });
  }
  const premier = lectures.find((l) => l.a_trancher)?.champ ?? champsTries(confiances ?? {})[0]?.[0];
  const parDefaut = pageDemandee === null ? (premier ?? null) : null;
  const champ = etat.champ ?? parDefaut;
  // The two readings of the chosen field, when they differ and nobody has settled it yet.
  const lecture = lectures.find((l) => l.champ === champ && l.a_trancher) ?? null;
  const zonesDuChamp = lecture
    ? [...lecture.premiere.zones, ...lecture.seconde.zones]
    : champ && positions?.[champ];
  const pageDuChamp = zonesDuChamp ? zonesDuChamp[0]?.page : undefined;
  const page = etat.page ?? pageDuChamp ?? pageDemandee ?? 1;
  return {
    champ,
    lecture,
    page,
    clic: etat.clic,
    setPage: (nouvelle: number) => setEtat({ ...etat, page: nouvelle }),
    // A field without a zone keeps the page shown.
    choisir: (nouveau: string) =>
      setEtat({
        ...etat,
        champ: nouveau,
        page: positions?.[nouveau]?.[0]?.page ?? page,
        clic: true,
      }),
    // "Voir page 2" of one reading: its field is chosen and that page shown.
    voirLecture: (nouveau: string, nouvellePage: number) =>
      setEtat({ ...etat, champ: nouveau, page: nouvellePage, clic: true }),
  };
}

/** Contrôle may already say the value was not found: then the list does not repeat it. */
const DEJA_DIT = "introuvable dans le document";

type Choisi = {
  libelle: string;
  niveau: NiveauConfiance | null;
  zones: Zone[];
  localise: boolean; // false: the position is unknown, not "not found"
};

/** What the page needs to know about the chosen field (null = nothing chosen). */
export function champChoisi(
  champ: string | null,
  positions: Positions,
  confiances: Confiances,
): Choisi | null {
  if (champ === null) return null;
  const conf = confiances[champ];
  return {
    libelle: conf?.libelle ?? champ,
    niveau: conf?.niveau ?? null,
    zones: positions?.[champ] ?? [],
    localise: positions !== null,
  };
}

/** Fields sorted from the most doubtful to the surest (server order within a level). */
export function champsTries(confiances: Confiances): [string, ConfianceChamp][] {
  return Object.entries(confiances).sort(
    ([, a], [, b]) => ORDRE.indexOf(a.niveau) - ORDRE.indexOf(b.niveau),
  );
}

type ListeProps = {
  confiances: Confiances;
  positions: Positions;
  choisi: string | null;
  onChoisir: (champ: string) => void;
};

/** Every evaluated field: level (colour + word), value, reasons; a click shows its zone. */
export function ListeConfiance({ confiances, positions, choisi, onChoisir }: ListeProps) {
  const champs = champsTries(confiances);
  return (
    <>
      <h2>
        Confiance par champ <small>{champs.length}</small>
      </h2>
      <p className="hint">Les plus douteux d'abord. Cliquez sur un champ pour voir où il est écrit.</p>
      <ol className="liste-confiance">
        {champs.map(([champ, c]) => {
          const niveau = NIVEAUX[c.niveau];
          const sansZone =
            positions !== null &&
            (positions[champ] ?? []).length === 0 &&
            !c.raisons.some((r) => r.toLowerCase().includes(DEJA_DIT));
          return (
            <li key={champ}>
              <button
                type="button"
                className={`champ-confiance bord-${niveau.ton}`}
                aria-pressed={champ === choisi}
                onClick={() => onChoisir(champ)}
              >
                <span className={`badge tone-${niveau.ton}`}>{niveau.libelle}</span>
                <span className="champ-nom">{c.libelle}</span>
                <span className="champ-valeur">{valeurTexte(c.valeur)}</span>
                {c.raisons.length > 0 && <small>{majuscule(c.raisons.join(" ; "))}</small>}
                {sansZone && <small className="muted">Non retrouvé dans le document</small>}
              </button>
            </li>
          );
        })}
      </ol>
    </>
  );
}

/** The reasons come in lower case (they are also used inside sentences). */
function majuscule(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}

/** One sentence on where the chosen value is, under the page buttons. */
function ouEstIl(choisi: Choisi, surCettePage: boolean): string {
  if (!choisi.localise) return `${choisi.libelle} : emplacement dans le document non disponible.`;
  if (choisi.zones.length === 0) return `${choisi.libelle} : non retrouvé dans le document.`;
  if (surCettePage) return `${choisi.libelle} : encadré sur cette page.`;
  const pages = [...new Set(choisi.zones.map((z) => z.page))];
  return `${choisi.libelle} : écrit page ${pages.join(", ")}.`;
}

/** One sentence on where the two readings are: "1re lecture encadrée sur cette page ; …". */
function ouSontLesLectures(lecture: ChampDeuxLectures, page: number): string {
  const ou = ({ valeur, zones }: Lecture) => {
    if (valeur === null) return "non lue";
    if (zones.length === 0) return "zone introuvable";
    if (zones.some((z) => z.page === page)) return "encadrée sur cette page";
    return `page ${zones[0]?.page}`;
  };
  return `${lecture.libelle} : 1re lecture, ${ou(lecture.premiere)} ; 2de lecture, ${ou(lecture.seconde)}.`;
}

/** Side of a frame where its name is written, never over the value itself: the first reading
 *  on the right, the second on the left, unless the edge of the page is too close. */
function coteEtiquette(zone: Zone, rang: number): "a-gauche" | "a-droite" {
  if (zone.x0 < zone.largeur_page * 0.25) return "a-droite";
  if (zone.x1 > zone.largeur_page * 0.75) return "a-gauche";
  return rang === 1 ? "a-droite" : "a-gauche";
}

type PageProps = {
  rapportId: number;
  nbPages: number;
  page: number;
  onPage: (page: number) => void;
  /** The chosen field: its label, level and zones (null = nothing framed). */
  choisi: Choisi | null;
  /** Scroll the frame into view: only after a click, not when the screen opens. */
  defiler: boolean;
  /** Zones of a passage cited by the assistant (#156), framed in their own style. */
  passage?: Zone[];
  /** Two readings of the chosen field that differ (#225): both framed, instead of `choisi`. */
  lecture?: ChampDeuxLectures | null;
};

/** One page of the PDF as an image, with the chosen field's zones framed over it. */
export function PageDocument({
  rapportId,
  nbPages,
  page,
  onPage,
  choisi,
  defiler,
  passage = [],
  lecture = null,
}: PageProps) {
  const [erreur, setErreur] = useState<number | null>(null);
  const zones = (lecture ? [] : (choisi?.zones ?? [])).filter((z) => z.page === page);
  const zonesPassage = passage.filter((z) => z.page === page);
  const zonesLectures = lecture
    ? [
        ...lecture.premiere.zones.map((zone) => ({ zone, rang: 1, nom: "1re lecture" })),
        ...lecture.seconde.zones.map((zone) => ({ zone, rang: 2, nom: "2de lecture" })),
      ].filter(({ zone }) => zone.page === page)
    : [];
  const ton = choisi?.niveau ? NIVEAUX[choisi.niveau].ton : "petrol";

  // Bring the framed zone into view when it appears after a click (on a phone, the page is
  // below the list; at opening the screen stays at the top). A stable ref callback runs when
  // the frame is mounted, not at every render (the detail page is re-read every 5 s).
  // scrollIntoView is missing in the test DOM.
  const montrer = useCallback((el: HTMLDivElement | null) => {
    el?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, []);

  return (
    <div className="page-document">
      <div className="page-nav">
        <button
          type="button"
          className="btn"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          ‹ Précédente
        </button>
        <span aria-live="polite">
          Page {page} sur {nbPages}
        </span>
        <button
          type="button"
          className="btn"
          disabled={page >= nbPages}
          onClick={() => onPage(page + 1)}
        >
          Suivante ›
        </button>
        <LienDocument rapportId={rapportId} format="pdf" />
      </div>
      {lecture ? (
        <p className="hint page-choisi">{ouSontLesLectures(lecture, page)}</p>
      ) : (
        choisi && <p className="hint page-choisi">{ouEstIl(choisi, zones.length > 0)}</p>
      )}
      {passage.length > 0 && (
        <p className="hint page-choisi">
          {zonesPassage.length > 0
            ? "Passage cité : encadré en pointillés sur cette page."
            : `Passage cité : page ${passage[0]?.page}.`}
        </p>
      )}
      {erreur === page ? (
        <p role="alert" className="alert">
          Impossible d'afficher la page {page}. Ouvrez le PDF pour la lire.
        </p>
      ) : (
        <div className="page-image">
          <img
            src={pageUrl(rapportId, page)}
            alt={`Page ${page} du document`}
            onError={() => setErreur(page)}
          />
          {zonesPassage.map((z, i) => (
            <div
              key={`passage-${z.x0}-${z.top}-${i}`}
              // The user came for this passage: bring it into view when the page opens.
              ref={i === 0 ? montrer : undefined}
              className="zone zone-passage"
              data-testid="zone-passage"
              style={styleZone(z)}
            />
          ))}
          {zones.map((z, i) => (
            <div
              key={`${choisi?.libelle}-${z.x0}-${z.top}-${i}`}
              ref={i === 0 && defiler ? montrer : undefined}
              className={`zone bord-${ton}`}
              data-testid="zone"
              style={styleZone(z)}
            />
          ))}
          {/* Two styles that never rely on the colour alone: a solid and a dashed frame, each
              with its name. The sentence above the page says the same to a screen reader. */}
          {zonesLectures.map(({ zone, rang, nom }, i) => (
            <div
              key={`${lecture?.champ}-${rang}-${zone.x0}-${zone.top}`}
              ref={i === 0 && defiler ? montrer : undefined}
              className={`zone zone-lecture zone-lecture-${rang}`}
              data-testid={`zone-lecture-${rang}`}
              style={styleZone(zone)}
              aria-hidden="true"
            >
              <span className={`etiquette ${coteEtiquette(zone, rang)}`}>{nom}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** Position of a zone over the page image, in percentages (follows the displayed size). */
export function styleZone(z: Zone) {
  return {
    left: `${(z.x0 / z.largeur_page) * 100}%`,
    top: `${(z.top / z.hauteur_page) * 100}%`,
    width: `${((z.x1 - z.x0) / z.largeur_page) * 100}%`,
    height: `${((z.bottom - z.top) / z.hauteur_page) * 100}%`,
  };
}

type DocumentProps = {
  rapportId: number;
  nbPages: number;
  positions: Positions;
  confiances: Confiances;
  /** The chosen field and page, held by the detail screen (its panel "Deux lectures en
   *  désaccord" changes them too). */
  zone: ReturnType<typeof useZoneChoisie>;
  /** Zones of a passage cited by the assistant. */
  passage?: Zone[];
};

/** Detail page: the list and the page side by side (the page goes under the list on a
 * phone). The review screen places the same two pieces in its own layout. */
export function DocumentConfiance({
  rapportId,
  nbPages,
  positions,
  confiances,
  zone,
  passage,
}: DocumentProps) {
  return (
    <div className="zones-detail">
      {Object.keys(confiances).length > 0 && (
        <div>
          <ListeConfiance
            confiances={confiances}
            positions={positions}
            choisi={zone.champ}
            onChoisir={zone.choisir}
          />
        </div>
      )}
      <PageDocument
        rapportId={rapportId}
        nbPages={nbPages}
        page={zone.page}
        onPage={zone.setPage}
        choisi={champChoisi(zone.champ, positions, confiances)}
        lecture={zone.lecture}
        defiler={zone.clic}
        passage={passage}
      />
    </div>
  );
}
