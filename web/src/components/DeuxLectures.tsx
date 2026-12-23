// The two readings of a critical field that differ (#225), side by side. DiagBase never chooses
// between them: nothing is preselected, and a click only fills the input box of the review.
import { useId } from "react";
import type { ChampDeuxLectures, Lecture } from "../api/client";
import { valeurTexte } from "../labels";

/** The values typed by the reviewer, shared with the table "Tous les champs extraits". */
export type Correction = {
  saisies: Record<string, string>;
  desactive: boolean;
  onSaisir: (champ: string, valeur: string) => void;
};

type Props = {
  lectures: ChampDeuxLectures[];
  /** Given by the review screen; without it the readings are shown read-only. */
  correction?: Correction;
  /** Shows the page where a reading is written; absent when there is no page (Word). */
  onVoir?: (champ: string, page: number) => void;
};

export function LecturesEnDesaccord({ lectures, correction, onVoir }: Props) {
  // A failed second reading and one that found nothing look the same: say what is known.
  const secondeVide = lectures.every((l) => l.seconde.valeur === null);
  return (
    <>
      {secondeVide && (
        <p className="hint">La 2de lecture n'a rien lu ici : elle a pu échouer.</p>
      )}
      {lectures.map((l) => (
        <fieldset key={l.champ} className="desaccord">
          <legend>{l.libelle}</legend>
          <div className="compare">
            <UneLecture rang={1} nom="1re lecture" lecture={l.premiere} champ={l} correction={correction} onVoir={onVoir} />
            <UneLecture rang={2} nom="2de lecture" lecture={l.seconde} champ={l} correction={correction} onVoir={onVoir} />
          </div>
          {correction ? <Saisie champ={l} correction={correction} /> : <Etat champ={l} />}
        </fieldset>
      ))}
    </>
  );
}

type UneLectureProps = {
  rang: 1 | 2;
  nom: string;
  lecture: Lecture;
  champ: ChampDeuxLectures;
  correction?: Correction;
  onVoir?: (champ: string, page: number) => void;
};

/** One reading: its name (same style as its frame on the page), value, page, "Reprendre". */
function UneLecture({ rang, nom, lecture, champ, correction, onVoir }: UneLectureProps) {
  const page = lecture.zones[0]?.page;
  const reprise = lecture.a_reprendre;
  return (
    <div className={`lecture lecture-${rang}`}>
      <span className="lecture-nom">{nom}</span>
      {lecture.valeur === null ? (
        <em>non lue</em>
      ) : (
        <strong className="lecture-valeur">{lecture.valeur}</strong>
      )}
      {onVoir && page !== undefined && (
        <button
          type="button"
          className="btn-link"
          aria-label={`Voir page ${page} : ${nom}, ${champ.libelle}`}
          onClick={() => onVoir(champ.champ, page)}
        >
          Voir page {page}
        </button>
      )}
      {onVoir && page === undefined && lecture.valeur !== null && (
        <small className="muted">Zone introuvable</small>
      )}
      {correction && reprise !== null && (
        <button
          type="button"
          className="btn"
          disabled={correction.desactive}
          aria-label={`Reprendre ${reprise}${uniteDe(champ)} (${nom}, ${champ.libelle})`}
          aria-pressed={correction.saisies[champ.champ] === reprise}
          onClick={() => correction.onSaisir(champ.champ, reprise)}
        >
          Reprendre {reprise}
          {uniteDe(champ)}
        </button>
      )}
      {correction && champ.modifiable && lecture.valeur !== null && reprise === null && (
        <small className="muted">À recopier du document : valeur arrondie ou unité à convertir.</small>
      )}
    </div>
  );
}

function uniteDe(champ: ChampDeuxLectures): string {
  return champ.unite_saisie ? ` ${champ.unite_saisie}` : "";
}

/** The input box of the review: empty until the reviewer types or takes a reading. */
function Saisie({ champ: l, correction }: { champ: ChampDeuxLectures; correction: Correction }) {
  const aide = useId(); // links the hint to the box for screen readers
  if (!l.modifiable) {
    return (
      <p className="hint">
        {l.champ.includes("[")
          ? "Cette ligne n'existe pas dans l'extraction, ou y figure en double : elle ne se corrige pas ici."
          : "Ce champ ne se corrige pas ici."}{" "}
        Voyez « Autres actions » plus bas (relancer, forcer ou rejeter).
      </p>
    );
  }
  return (
    <div className="lecture-saisie">
      <label>
        Valeur retenue{l.unite_saisie && ` (en ${l.unite_saisie})`} : {l.libelle}
        <input
          aria-describedby={aide}
          disabled={correction.desactive}
          value={correction.saisies[l.champ] ?? ""}
          onChange={(e) => correction.onSaisir(l.champ, e.target.value)}
        />
      </label>
      <small id={aide} className="muted">
        Rien n'est enregistré avant « Enregistrer la décision ». Laissé vide, le champ bloque encore.
      </small>
    </div>
  );
}

/** Detail page: where the field stands, in words. */
function Etat({ champ: l }: { champ: ChampDeuxLectures }) {
  if (l.a_trancher) return <p className="hint">Pas encore tranché : le champ est vide.</p>;
  if (l.valeur_retenue === null || l.valeur_retenue === "") {
    return <p className="hint">Accepté vide par un relecteur.</p>;
  }
  return (
    <p className="hint">
      Tranché en revue. Valeur retenue : <strong>{valeurTexte(l.valeur_retenue)}</strong>
    </p>
  );
}
