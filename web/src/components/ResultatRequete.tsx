import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import {
  api,
  type DemandeExport,
  type FormatExport,
  type RefusRequete,
  type ReponseRequete,
  type VarianteIn,
} from "../api/client";
import { frDate, frNombre } from "../labels";

const MAX_LIGNES = 200; // same as the HTMX page: the export holds every row
const CLASSES = ["classe", "classe_ges"];

type Props = {
  reponse: ReponseRequete;
  /** Ask the same question again with the chosen spellings ([] = exactly what was written).
   *  Absent (the assistant): the other spellings are only mentioned. */
  onVariantes?: (variantes: VarianteIn[]) => void;
  /** Put another wording in the question box (close values of an empty result). */
  onReformuler: (question: string) => void;
  /** What to export when the server kept no query number (a visitor has no history). */
  exportSansNumero?: DemandeExport;
  /** Combined answer of the assistant (#220): number the lines L1, L2… (cited by the written
   *  answer); the value is the prefix of the rows' ids. */
  idLignes?: string;
};

/** The answer to a query: what was understood, completeness, rows, export, SQL. */
export function ResultatRequete({
  reponse,
  onVariantes,
  onReformuler,
  exportSansNumero,
  idLignes,
}: Props) {
  const r = reponse;
  const demandeExport =
    r.requete_id !== null ? { requete_id: r.requete_id } : exportSansNumero;
  return (
    <section className="panel reponse" aria-label="Réponse" data-aide="questions-reponse">
      <p className="compris">{r.reformulation}</p>
      {r.variantes.length > 0 &&
        (onVariantes ? (
          // key: a new answer starts with the server's default choice again.
          <Variantes key={r.requete_id} reponse={r} onVariantes={onVariantes} />
        ) : (
          <p className="hint">
            D'autres écritures de vos valeurs existent dans la base : ouvrez la question dans
            Questions pour choisir celles à inclure.
          </p>
        ))}
      {r.variantes_appliquees.length > 0 && (
        <p className="hint">
          Écritures incluses :{" "}
          {r.variantes_appliquees.map((v) => `« ${v.valeur} »`).join(", ")}.
        </p>
      )}
      <Completude reponse={r} />
      {r.nb_lignes === 0 && r.valeurs_proches.length > 0 && (
        <p className="hint">
          Aucun résultat. Valeurs proches dans la base :{" "}
          {r.valeurs_proches.map((v) =>
            v.proches.map((p) => (
              <button
                key={`${v.colonne}|${p}`}
                type="button"
                className="chip"
                onClick={() =>
                  onReformuler((r.question ?? "").replace(v.valeur, p))
                }
              >
                {p}
              </button>
            )),
          )}
        </p>
      )}
      {r.nb_lignes > 0 && <TableResultat reponse={r} idLignes={idLignes} />}
      {demandeExport && (
        <div className="actions-ligne" data-aide="questions-export">
          <Export demande={demandeExport} />
        </div>
      )}
      <details>
        <summary>SQL exécuté</summary>
        <pre>{r.sql}</pre>
        <p className="hint">
          Exécuté en lecture seule, sur la vue v_diagnostics_complets
          uniquement.
          {r.dictionnaire_genere_le &&
            ` Dictionnaire des valeurs du ${frDate(r.dictionnaire_genere_le)}.`}
        </p>
      </details>
    </section>
  );
}

/** A query refused by the guard (or by the translation): the reason, then the SQL if any. */
export function RefusAffiche({ refus }: { refus: RefusRequete }) {
  return (
    <section className="panel" aria-label="Réponse">
      <div role="alert" className="alert">
        <strong>Requête refusée.</strong> {refus.motif}
      </div>
      {refus.reformulation && <p className="compris">{refus.reformulation}</p>}
      {refus.sql && (
        <details>
          <summary>SQL proposé</summary>
          <pre>{refus.sql}</pre>
        </details>
      )}
    </section>
  );
}

function Completude({ reponse: r }: { reponse: ReponseRequete }) {
  const { nb_lignes_incompletes, colonnes_avec_vides, detail_colonnes } =
    r.completude;
  return (
    <>
      <p
        className={
          nb_lignes_incompletes > 0 ? "completude incomplet" : "completude"
        }
      >
        <strong>{frNombre(r.nb_lignes)}</strong> ligne(s)
        {r.tronque && ", limite atteinte : affinez la question"}.{" "}
        {nb_lignes_incompletes > 0
          ? `${nb_lignes_incompletes} ligne(s) ont des champs vides (${colonnes_avec_vides
              .map((c) => r.libelles[c] ?? c)
              .join(
                ", ",
              )}) : un champ vide signifie « non renseigné dans le rapport », pas « absent ».`
          : "Aucun champ vide."}
      </p>
      {detail_colonnes.length > 0 && (
        <details className="completude-detail">
          <summary>Détail par colonne</summary>
          <ul>
            {detail_colonnes.map((d) => (
              <li key={d.colonne}>
                {r.libelles[d.colonne] ?? d.colonne} : vide sur {frNombre(d.nb_vides)}{" "}
                ligne(s) sur {frNombre(d.nb_lignes)} ({frNombre(d.pourcentage)}{" "}
                %)
              </li>
            ))}
          </ul>
          {r.tronque && (
            <p className="hint">
              Calculé sur les lignes affichées, pas sur toute la base.
            </p>
          )}
        </details>
      )}
    </>
  );
}

type VariantesProps = {
  reponse: ReponseRequete;
  onVariantes: (v: VarianteIn[]) => void;
};

/** Other spellings found in the base: proposed, never applied without asking. */
function Variantes({ reponse, onVariantes }: VariantesProps) {
  const [cochees, setCochees] = useState<Set<number>>(
    () =>
      new Set(
        reponse.variantes.flatMap((v, i) => (v.incluse_par_defaut ? [i] : [])),
      ),
  );

  function basculer(i: number) {
    setCochees((avant) => {
      const apres = new Set(avant);
      if (apres.has(i)) apres.delete(i);
      else apres.add(i);
      return apres;
    });
  }

  function relancer() {
    const retenues = reponse.variantes
      .filter((_, i) => cochees.has(i))
      .map((v) => ({ colonne: v.colonne, valeur: v.valeur }));
    onVariantes(retenues);
  }

  return (
    <fieldset className="variantes">
      <legend>D'autres écritures existent dans la base. Les inclure ?</legend>
      {reponse.variantes.map((v, i) => (
        <label key={`${v.colonne}|${v.valeur}`}>
          <input
            type="checkbox"
            checked={cochees.has(i)}
            onChange={() => basculer(i)}
          />{" "}
          « {v.valeur} » au lieu de « {v.ecrit} »{" "}
          <span className="muted">({v.nb_lignes ?? "?"} ligne(s))</span>
        </label>
      ))}
      <p>
        <button type="button" className="btn btn-small" onClick={relancer}>
          Relancer avec ce choix
        </button>{" "}
        <span className="hint">
          Tout décocher = exactement ce que vous avez écrit.
        </span>
      </p>
    </fieldset>
  );
}

/** Id of line `n` (from 1) of a numbered table: the assistant's "[L2]" brings it into view. */
export function idLigne(prefixe: string, n: number): string {
  return `${prefixe}-ligne-${n}`;
}

function TableResultat({ reponse: r, idLignes }: { reponse: ReponseRequete; idLignes?: string }) {
  return (
    <>
      <div className="table-scroll">
        <table className="data resultats-requete">
          <thead>
            <tr>
              {idLignes && <th scope="col">Ligne</th>}
              {r.colonnes.map((c) => (
                <th key={c} scope="col">
                  {r.libelles[c] ?? c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.lignes.slice(0, MAX_LIGNES).map((ligne, i) => (
              // Rows have no id of their own: their position is a stable key for one answer.
              <tr
                key={i}
                id={idLignes ? idLigne(idLignes, i + 1) : undefined}
                tabIndex={idLignes ? -1 : undefined}
              >
                {idLignes && <td className="numero-ligne">L{i + 1}</td>}
                {ligne.map((valeur, j) => (
                  <Cellule
                    key={j}
                    colonne={r.colonnes[j] ?? ""}
                    valeur={valeur}
                  />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {r.nb_lignes > MAX_LIGNES && (
        <p className="hint">
          {MAX_LIGNES} premières lignes affichées ; l'export contient les{" "}
          {r.nb_lignes} lignes.
        </p>
      )}
    </>
  );
}

type CelluleProps = {
  colonne: string;
  valeur: ReponseRequete["lignes"][number][number];
};

function Cellule({ colonne, valeur }: CelluleProps) {
  if (valeur === null || valeur === "") {
    return (
      <td className="vide">
        <span className="muted" title="Non renseigné dans le rapport">
          —
        </span>
      </td>
    );
  }
  if (typeof valeur === "boolean") return <td>{valeur ? "oui" : "non"}</td>;
  if (colonne === "rapport_id") {
    return (
      <td className="num">
        <Link to={`/rapports/${valeur}`}>{valeur}</Link>
      </td>
    );
  }
  if (CLASSES.includes(colonne)) {
    return (
      <td>
        <span className={`classe c-${valeur}`}>{valeur}</span>
      </td>
    );
  }
  if (typeof valeur === "number")
    return <td className="num">{frNombre(valeur)}</td>;
  return <td>{valeur}</td>;
}

/** Export buttons: the server runs the stored SQL again and sends a file with its origin. */
function Export({ demande }: { demande: DemandeExport }) {
  const exporter = useMutation({
    mutationFn: (format: FormatExport) => api.exporter(demande, format),
    onSuccess: ({ fichier, nom }) => telecharger(fichier, nom),
  });
  return (
    <>
      <button
        type="button"
        className="btn btn-small"
        disabled={exporter.isPending}
        onClick={() => exporter.mutate("csv")}
      >
        Exporter en CSV
      </button>
      <button
        type="button"
        className="btn btn-small"
        disabled={exporter.isPending}
        onClick={() => exporter.mutate("xlsx")}
      >
        Exporter en Excel
      </button>
      {exporter.isError && (
        <span role="alert" className="alert">
          {exporter.error.message}
        </span>
      )}
    </>
  );
}

/** Saves a file received by fetch(): a temporary link with `download`, clicked once. */
function telecharger(fichier: Blob, nom: string) {
  const url = URL.createObjectURL(fichier);
  const lien = document.createElement("a");
  lien.href = url;
  lien.download = nom;
  lien.click();
  URL.revokeObjectURL(url);
}
