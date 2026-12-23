import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { api, exportRevueUrl, type EntreeRevue } from "../api/client";
import { CausesFrequentes } from "../components/CausesFrequentes";
import { LiensExport } from "../components/LiensExport";
import { useDomaine, useLibelleType } from "../domaine";
import { frDate } from "../labels";
import { useMoi } from "../useMoi";

const REFRESH_MS = 10000;

/** The review queue, in the order chosen by the server (impact, then age). Relecteur only. */
export function RevueFilePage() {
  const navigate = useNavigate();
  const { domaine } = useDomaine();
  const query = useQuery({
    queryKey: ["revue", "file", domaine],
    queryFn: () => api.fileRevue(domaine),
    refetchInterval: REFRESH_MS,
  });
  // "Start": ask the server which report comes next (it skips those a colleague has open).
  const commencer = useMutation({
    mutationFn: () => api.suivant(null, domaine),
    onSuccess: ({ rapport_id }) => {
      if (rapport_id !== null) navigate(`/revue/${rapport_id}`);
    },
  });

  if (query.isPending) return <p className="hint">Chargement…</p>;
  if (query.isError) {
    // 403 for a "lecteur": the server refuses, the screen just repeats why.
    return (
      <p role="alert" className="alert">
        {query.error.message}
      </p>
    );
  }
  const { rapports, regle } = query.data;
  return (
    <>
      <div className="headline">
        <h1>
          File de revue <small>{rapports.length} rapport(s)</small>
        </h1>
        {rapports.length > 0 && (
          <div className="headline-actions">
            <LiensExport url={(format) => exportRevueUrl(format, domaine)} />
            <button
              type="button"
              className="btn btn-primary"
              data-aide="revue-commencer"
              disabled={commencer.isPending}
              onClick={() => commencer.mutate()}
            >
              Commencer la revue
            </button>
          </div>
        )}
      </div>
      {commencer.data?.rapport_id === null && (
        <p className="hint">Tous les rapports en attente sont ouverts par des collègues.</p>
      )}
      {rapports.length === 0 ? (
        <p className="lede">
          Aucun rapport n'attend de décision. Les nouveaux dépôts arrivent ici quand le score est
          sous le seuil ou qu'un désaccord avec la référence doit être arbitré.
        </p>
      ) : (
        <>
          <CausesFrequentes />
          <p className="hint">Ordre de la file : {regle}</p>
          <TableFile rapports={rapports} />
        </>
      )}
    </>
  );
}

function TableFile({ rapports }: { rapports: EntreeRevue[] }) {
  const typeLabel = useLibelleType();
  const moi = useMoi();
  return (
    <div className="table-scroll" data-aide="revue-file">
      <table className="data">
        <thead>
          <tr>
            <th className="num">Rang</th>
            <th>Fichier</th>
            <th>Type</th>
            <th className="num">Score</th>
            <th>Pourquoi en revue</th>
            <th className="num" title="rapports corrigés par une même décision">
              Impact
            </th>
            <th>En revue depuis</th>
            <th>Ouvert par</th>
          </tr>
        </thead>
        <tbody>
          {rapports.map((r) => {
            const ouvertParAutre = r.verrou_par !== null && r.verrou_par !== moi.data?.login;
            return (
              <tr key={r.id} className={ouvertParAutre ? "locked" : undefined}>
                <td className="num">{r.rang}</td>
                <td>
                  <Link to={`/revue/${r.id}`}>{r.fichier}</Link>
                </td>
                <td>{typeLabel(r.type)}</td>
                <td className="num">{r.score ?? "—"}</td>
                <td className="wrap">{raison(r)}</td>
                <td className="num">
                  {r.impact > 1 ? `${r.impact} rapports` : "ce rapport"}
                </td>
                <td>{frDate(r.en_revue_depuis)}</td>
                <td>{ouvertParAutre ? r.verrou_par : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Same reason as the HTMX queue: first blocking error, else disagreements, else the score. */
function raison(r: EntreeRevue): string {
  const [premiere, ...autres] = r.erreurs_bloquantes;
  if (premiere) return autres.length ? `${premiere} (+${autres.length})` : premiere;
  if (r.nb_desaccords > 0) return `${r.nb_desaccords} désaccord(s) avec la référence`;
  if (r.score === null) return "extraction inexploitable";
  return "score sous le seuil";
}
