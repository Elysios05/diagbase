import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import {
  api,
  exportSuiviUrl,
  type ListeRapports,
  type RapportResume,
  type Statut,
} from "../api/client";
import { LiensExport } from "../components/LiensExport";
import { useDomaine, useLibelleType } from "../domaine";
import { STATUT_LABELS, STATUTS, frDate, statutTone } from "../labels";

const REFRESH_MS = 5000; // the queue moves while workers run: refresh like the HTMX page

/** Read-only follow-up of the reports, filtered by status (?statut=… in the URL). */
export function SuiviPage() {
  // The filter lives in the URL so that a filtered list can be bookmarked or shared.
  const [searchParams, setSearchParams] = useSearchParams();
  const statut = parseStatut(searchParams.get("statut"));
  const { domaine } = useDomaine();

  const query = useQuery({
    queryKey: ["rapports", statut, domaine],
    queryFn: () => api.rapports(statut, domaine),
    refetchInterval: REFRESH_MS,
  });

  function choisir(next: Statut | null) {
    setSearchParams(next ? { statut: next } : {});
  }

  return (
    <>
      <div className="headline">
        <h1>Suivi des rapports</h1>
        <LiensExport url={(format) => exportSuiviUrl(format, statut, domaine)} />
      </div>
      {query.isPending && <p className="hint">Chargement…</p>}
      {query.isError && (
        <p role="alert" className="alert">
          {query.error.message}
        </p>
      )}
      {query.data && (
        <>
          <FiltresStatut compteurs={query.data.compteurs} actif={statut} onChoisir={choisir} />
          <TableRapports
            rapports={query.data.rapports}
            total={totalFiltre(query.data.compteurs, statut)}
          />
        </>
      )}
    </>
  );
}

/** How many reports match the filter (the list itself holds only the most recent ones). */
function totalFiltre(compteurs: ListeRapports["compteurs"], statut: Statut | null): number {
  if (statut) return compteurs[statut] ?? 0;
  return Object.values(compteurs).reduce((sum, n) => sum + n, 0);
}

function parseStatut(value: string | null): Statut | null {
  return STATUTS.find((s) => s === value) ?? null;
}

type FiltresProps = {
  compteurs: ListeRapports["compteurs"];
  actif: Statut | null;
  onChoisir: (statut: Statut | null) => void;
};

/** One button per status with its count; the pressed one is the current filter. */
function FiltresStatut({ compteurs, actif, onChoisir }: FiltresProps) {
  const total = Object.values(compteurs).reduce((sum, n) => sum + n, 0);
  return (
    <fieldset className="filtres" data-aide="suivi-filtres">
      <legend className="sr-only">Filtrer par état</legend>
      <button type="button" aria-pressed={actif === null} onClick={() => onChoisir(null)}>
        Tous <span className="count">{total}</span>
      </button>
      {STATUTS.map((s) => (
        <button
          key={s}
          type="button"
          aria-pressed={actif === s}
          className={`tone-${statutTone(s)}`}
          onClick={() => onChoisir(s)}
        >
          {STATUT_LABELS[s]} <span className="count">{compteurs[s] ?? 0}</span>
        </button>
      ))}
    </fieldset>
  );
}

function TableRapports({ rapports, total }: { rapports: RapportResume[]; total: number }) {
  const typeLabel = useLibelleType();
  // The server sends the most recently updated reports only: say so when some are left out.
  const resume =
    rapports.length < total
      ? `Les ${rapports.length} derniers mis à jour sur ${total}`
      : `${rapports.length} rapport(s) affiché(s)`;
  return (
    <>
      <p className="hint" aria-live="polite">
        {resume} · actualisé automatiquement
      </p>
      <div className="table-scroll" data-aide="suivi-table">
        <table className="data">
          <thead>
            <tr>
              <th className="num">N°</th>
              <th>Fichier</th>
              <th>État</th>
              <th>Type</th>
              <th className="num">Score</th>
              <th className="num" title="structure / données">
                Reprises
              </th>
              <th>Mis à jour</th>
            </tr>
          </thead>
          <tbody>
            {rapports.map((r) => (
              <tr key={r.id}>
                <td className="num">{r.id}</td>
                <td>
                  <Link to={`/rapports/${r.id}`}>{r.fichier}</Link>
                  {r.ocr && <span className="tag">OCR</span>}
                </td>
                <td>
                  <span className={`badge tone-${statutTone(r.statut)}`}>
                    {STATUT_LABELS[r.statut]}
                  </span>
                  {r.verrou_par && <span className="tag">en revue : {r.verrou_par}</span>}
                </td>
                <td>{typeLabel(r.type)}</td>
                <td className="num">{r.score ?? "—"}</td>
                <td className="num">
                  {r.retry_structure} / {r.retry_donnees}
                </td>
                <td>{frDate(r.maj_le)}</td>
              </tr>
            ))}
            {rapports.length === 0 && (
              <tr>
                <td colSpan={7} className="empty">
                  Aucun rapport pour ce filtre.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}
