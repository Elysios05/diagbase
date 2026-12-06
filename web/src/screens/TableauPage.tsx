import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type Statut, type TableauDeBord } from "../api/client";
import { ErreurServeur } from "../components/ErreurServeur";
import { Derives } from "../components/tableau/Derives";
import { Autotest, Journal } from "../components/tableau/Exploitation";
import { Progression } from "../components/tableau/Progression";
import { Sante } from "../components/tableau/Sante";
import { STATUT_LABELS, STATUTS, frNombre, statutTone } from "../labels";
import { useMoi } from "../useMoi";

const REFRESH_MS = 30_000;

/** Dashboard (SPEC §9, issues #23 and #56): for every role; the self-test, the journal and
 *  the extraction cap are shown to administrators only (the server checks it anyway). */
export function TableauPage() {
  const moi = useMoi();
  const tableau = useQuery({
    queryKey: ["tableau"],
    queryFn: api.tableauDeBord,
    refetchInterval: REFRESH_MS,
  });
  const d = tableau.data;

  return (
    <>
      <h1>Tableau de bord</h1>
      <ErreurServeur erreur={tableau.error} />
      {tableau.isPending && <p className="hint">Chargement…</p>}
      {d && <Indicateurs d={d} />}
      <div className="grid-2 grid-tableau">
        <Progression />
        {d && (
          <Derives
            alertes={d.alertes_derive}
            seuilPoints={d.seuil_derive_points}
          />
        )}
        {d && <Volumes volumes={d.volumes} />}
        {d && (
          <Sante
            battementS={d.worker_dernier_battement_s}
            alertes={d.alertes_workers}
            delaiMinutes={d.alerte_worker_delai_minutes}
          />
        )}
      </div>
      {moi.data?.role === "admin" && (
        <div className="grid-2 grid-tableau">
          <Autotest />
          <Journal />
        </div>
      )}
    </>
  );
}

/** The four headline numbers, worded like the HTMX dashboard. */
function Indicateurs({ d }: { d: TableauDeBord }) {
  return (
    <div className="kpis">
      <div className="kpi">
        <span className="kpi-label">Rapports reçus</span>
        <strong className="kpi-value">{frNombre(d.nb_rapports)}</strong>
        <span className="kpi-ctx">
          {frNombre(d.en_cours)} en cours de traitement
        </span>
      </div>
      <div className="kpi">
        <span className="kpi-label">Validés sans intervention</span>
        <strong className="kpi-value">
          {d.taux_validation_auto === null
            ? "—"
            : `${Math.round(d.taux_validation_auto * 100)} %`}
        </strong>
        <span className="kpi-ctx">
          {d.valides_auto} sur {d.termines} rapports versés · seuil{" "}
          {d.seuil_qualite}/100
        </span>
      </div>
      <Link
        className={`kpi kpi-link${d.file_de_revue ? " kpi-signal" : ""}`}
        to="/suivi?statut=REVIEW_REQUIRED"
      >
        <span className="kpi-label">À revoir</span>
        <strong className="kpi-value">{frNombre(d.file_de_revue)}</strong>
        <span className="kpi-ctx">
          {d.plus_ancien_en_revue_jours === null
            ? "file vide"
            : `le plus ancien attend depuis ${d.plus_ancien_en_revue_jours} j`}
        </span>
      </Link>
      <div className="kpi">
        <span className="kpi-label">Coût IA estimé</span>
        <strong className="kpi-value">{frNombre(d.cout_ia_total)} $</strong>
        <span className="kpi-ctx">
          {d.cout_ia_par_rapport === null
            ? "—"
            : `${frNombre(d.cout_ia_par_rapport * 100)} cents par rapport`}
        </span>
      </div>
    </div>
  );
}

/** Number of reports in each state; a link opens the follow-up filtered on that state. */
function Volumes({ volumes }: { volumes: Record<string, number> }) {
  const presents = STATUTS.filter((s: Statut) => (volumes[s] ?? 0) > 0);
  return (
    <section className="panel" aria-labelledby="titre-volumes">
      <h2 id="titre-volumes">Volumes par état</h2>
      {presents.length === 0 ? (
        <p>Aucun rapport pour l'instant.</p>
      ) : (
        <table className="compact">
          <tbody>
            {presents.map((s) => (
              <tr key={s}>
                <td>
                  <Link
                    to={`/suivi?statut=${s}`}
                    className={`badge tone-${statutTone(s)}`}
                  >
                    {STATUT_LABELS[s]}
                  </Link>
                </td>
                <td className="num">{frNombre(volumes[s] ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
