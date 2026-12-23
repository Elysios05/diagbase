// Activity of the last 30 days (issue #231): a small curve under a headline number, and the
// same figures day by day in a table. The curve itself is hidden from screen readers: the
// sentence under it and the table say the same thing in words.
import type { TableauDeBord } from "../api/client";
import { frJour, frNombre } from "../labels";

export type JourActivite = TableauDeBord["activite"][number];

const LARGEUR = 220;
const HAUTEUR = 34;
const MARGE = 2; // keeps the thickness of the line inside the drawing

/** `null` = the history does not cover that day: the line starts at the first known day. */
export function Courbe({ valeurs }: { valeurs: (number | null)[] }) {
  const max = Math.max(1, ...valeurs.map((v) => v ?? 0));
  const pas = LARGEUR / (valeurs.length - 1);
  const points = valeurs
    .map((v, i) =>
      v === null ? null : `${i * pas},${HAUTEUR - MARGE - (v / max) * (HAUTEUR - 2 * MARGE)}`,
    )
    .filter((point) => point !== null)
    .join(" ");

  return (
    <svg
      className="courbe devoile"
      viewBox={`0 0 ${LARGEUR} ${HAUTEUR}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <polyline points={points} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** Curve of one series with its sentence, or the reason why there is no curve. */
export function CourbeActivite({
  activite,
  serie,
  phrase,
  vide,
}: {
  activite: JourActivite[];
  serie: "deposes" | "verses" | "en_revue";
  /** Sentence under the curve, from the known values and the period (« en 30 jours »). */
  phrase: (valeurs: number[], periode: string) => string;
  /** Said when every known value is zero. */
  vide: string;
}) {
  const connus = activite.filter((j) => j[serie] !== null);
  const premier = connus[0];
  if (!premier || connus.length < 2) return <CourbeAbsente texte="Historique indisponible" />;

  const valeurs = connus.map((j) => j[serie] ?? 0);
  if (valeurs.every((v) => v === 0)) return <CourbeAbsente texte={vide} />;

  const complet = connus.length === activite.length;
  const periode = complet ? `en ${activite.length} jours` : `depuis le ${frJour(premier.jour)}`;
  return (
    <>
      <Courbe valeurs={activite.map((j) => j[serie])} />
      <span className="kpi-ctx">{phrase(valeurs, periode)}</span>
    </>
  );
}

function CourbeAbsente({ texte }: { texte: string }) {
  return <span className="kpi-ctx courbe-absente">{texte}</span>;
}

/** The figures behind the curves, most recent day first. */
export function ActiviteDetail({ activite }: { activite: JourActivite[] }) {
  const nombre = (n: number | null) => (n === null ? "—" : frNombre(n));
  return (
    <details className="activite-detail">
      <summary>Voir l'activité jour par jour</summary>
      <div className="table-scroll-nue activite-table">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Jour</th>
              <th scope="col" className="num">Déposés</th>
              <th scope="col" className="num">Versés</th>
              <th scope="col" className="num">En revue le soir</th>
            </tr>
          </thead>
          <tbody>
            {[...activite].reverse().map((j) => (
              <tr key={j.jour}>
                <th scope="row">{frJour(j.jour)}</th>
                <td className="num">{nombre(j.deposes)}</td>
                <td className="num">{nombre(j.verses)}</td>
                <td className="num">{nombre(j.en_revue)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
