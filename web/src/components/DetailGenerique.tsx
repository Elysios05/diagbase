import { Fragment } from "react";
import type { CelluleListe, ChampDocument, ListeDocument } from "../api/client";
import { frJour, frNombre } from "../labels";

type Valeur = ChampDocument["valeur"];

/** « total HT » -> « Total HT »: the domains write their labels in lower case. */
function majuscule(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}

const DATE_ISO = /^\d{4}-\d{2}-\d{2}$/;

/** A value as read, written the French way; null when the AI read nothing. */
function texteValeur(valeur: Valeur, unite: string | null): string | null {
  if (valeur === null) return null;
  let texte: string;
  if (typeof valeur === "number") texte = frNombre(valeur);
  else if (typeof valeur === "boolean") texte = valeur ? "oui" : "non";
  else texte = DATE_ISO.test(valeur) ? frJour(valeur) : valeur;
  return unite ? `${texte} ${unite}` : texte;
}

/** One value, or « non lu » for a field left empty: never hidden (the reader must know). */
function ValeurLue({ valeur, unite }: { valeur: Valeur; unite: string | null }) {
  const texte = texteValeur(valeur, unite);
  return texte === null ? <span className="muted">non lu</span> : <>{texte}</>;
}

type Props = { champs: ChampDocument[]; listes: ListeDocument[] };

/** What was read in a document of a showcase domain (invoice, lease, vehicle inspection):
 *  every field of its schema, then its lists of rows. Nothing is computed by the screen. */
export function DetailGenerique({ champs, listes }: Props) {
  if (champs.length === 0 && listes.length === 0) {
    return <p className="hint">Pas encore extrait.</p>;
  }
  return (
    <>
      <dl className="kv kv-champs">
        {champs.map((c) => (
          // Fragment: the grid of .kv needs <dt> and <dd> as direct children.
          <Fragment key={c.chemin}>
            <dt>{majuscule(c.libelle)}</dt>
            <dd>
              <ValeurLue valeur={c.valeur} unite={c.unite} />
            </dd>
          </Fragment>
        ))}
      </dl>
      {listes.map((l) => (
        <TableListe key={l.chemin} liste={l} />
      ))}
    </>
  );
}

/** A list of rows (invoice lines, tenants, defects), one column per field of a row. */
function TableListe({ liste }: { liste: ListeDocument }) {
  return (
    <>
      <h3>
        {majuscule(liste.libelle)} <small>{liste.lignes.length} ligne(s)</small>
      </h3>
      {liste.lignes.length === 0 ? (
        <p className="hint">Aucune ligne lue.</p>
      ) : (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                {liste.colonnes.map((c) => (
                  <th key={c.nom}>{majuscule(c.libelle)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {liste.lignes.map((ligne, i) => (
                // Rows have no id of their own: their position in the document is their key.
                <tr key={i}>
                  {ligne.map((cellule, j) => (
                    <Cellule key={liste.colonnes[j]?.nom ?? j} cellule={cellule} />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function Cellule({ cellule }: { cellule: CelluleListe }) {
  const nombre = typeof cellule.valeur === "number";
  return (
    <td className={nombre ? "num" : undefined}>
      <ValeurLue valeur={cellule.valeur} unite={cellule.unite} />
    </td>
  );
}
