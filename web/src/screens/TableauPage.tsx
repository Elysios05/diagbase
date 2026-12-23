import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { BandeauAssistant, BlocDomaine, Entete, Indicateurs, Priorites } from "../accueil/Accueil";
import { BlocIndicateur } from "../accueil/BlocIndicateur";
import { api, type Statut, type TableauDeBord } from "../api/client";
import { ErreurServeur } from "../components/ErreurServeur";
import { Derives } from "../components/tableau/Derives";
import { Autotest, Journal } from "../components/tableau/Exploitation";
import { Progression } from "../components/tableau/Progression";
import { Sante } from "../components/tableau/Sante";
import { STATUT_LABELS, STATUTS, frNombre, statutTone } from "../labels";
import { useDomaine } from "../domaine";
import { useMoi } from "../useMoi";

const REFRESH_MS = 30_000;

/** Home page (SPEC §9, issues #23, #56 and #226): the domain's headline, business numbers,
 *  what to handle first and the domain's own block, then the operations panels. The
 *  self-test, the journal and the extraction cap are shown to administrators only (the server
 *  checks it anyway). */
export function TableauPage() {
  const moi = useMoi();
  const { domaine } = useDomaine();
  const tableau = useQuery({
    queryKey: ["tableau", domaine],
    queryFn: () => api.tableauDeBord(domaine),
    refetchInterval: REFRESH_MS,
  });
  const d = tableau.data;

  return (
    <>
      <Entete d={d} />
      <ErreurServeur erreur={tableau.error} />
      {tableau.isPending && <p className="hint">Chargement…</p>}
      {d && <Indicateurs d={d} />}
      <div className="accueil-blocs">
        <Priorites />
        {d?.indicateur && <BlocIndicateur indicateur={d.indicateur} />}
        {d && <BlocDomaine d={d} />}
      </div>
      <BandeauAssistant />

      <h2 className="titre-section">Exploitation</h2>
      <div className="grid-2 grid-tableau">
        <Progression />
        {d && <Derives alertes={d.alertes_derive} seuilPoints={d.seuil_derive_points} />}
        {d && <Volumes volumes={d.volumes} />}
        {d && (
          <Sante
            battementS={d.worker_dernier_battement_s}
            alertes={d.alertes_workers}
            delaiMinutes={d.alerte_worker_delai_minutes}
          />
        )}
        {d && <CoutIa d={d} />}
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

/** Estimated cost of the AI calls (an operations figure, moved out of the headline numbers
 *  with #226). */
function CoutIa({ d }: { d: TableauDeBord }) {
  return (
    <section className="panel" aria-labelledby="titre-cout">
      <h2 id="titre-cout">Coût IA estimé</h2>
      <p className="chiffre-fort">{frNombre(d.cout_ia_total)} $</p>
      <p className="hint">
        {d.cout_ia_par_rapport === null
          ? "—"
          : `${frNombre(d.cout_ia_par_rapport * 100)} cents par rapport`}
      </p>
    </section>
  );
}

/** Number of reports in each state; a link opens the follow-up filtered on that state. */
function Volumes({ volumes }: { volumes: Record<string, number> }) {
  const presents = STATUTS.filter((s: Statut) => (volumes[s] ?? 0) > 0);
  return (
    <section className="panel" aria-labelledby="titre-volumes" data-aide="tableau-volumes">
      <h2 id="titre-volumes">Volumes par état</h2>
      {presents.length === 0 ? (
        <p>Aucun rapport pour l'instant.</p>
      ) : (
        <table className="compact">
          <tbody>
            {presents.map((s) => (
              <tr key={s}>
                <td>
                  <Link to={`/suivi?statut=${s}`} className={`badge tone-${statutTone(s)}`}>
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
