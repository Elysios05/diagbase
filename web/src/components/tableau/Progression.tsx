import { useQuery } from "@tanstack/react-query";
import { api, type ProgressionPipeline } from "../../api/client";
import { frDuree, frNombre } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const PROGRESSION_KEY = ["tableau", "progression"];
const REFRESH_MS = 5000; // the workers move reports every few seconds

/** Pipeline progress (issue #56): what the workers have left, how fast, how long. The cap is
 *  only shown here; administrators set it in Administration → Réglages (issue #76). */
export function Progression() {
  const progression = useQuery({
    queryKey: PROGRESSION_KEY,
    queryFn: api.progression,
    refetchInterval: REFRESH_MS,
  });
  const p = progression.data;

  return (
    <section className="panel" aria-labelledby="titre-progression" data-aide="tableau-progression">
      <h2 id="titre-progression">Progression de la pipeline</h2>
      <ErreurServeur erreur={progression.error} />
      {p && (
        <>
          <p className="progression">
            <progress
              value={p.pourcentage}
              max={100}
              aria-labelledby="pourcentage-traite"
            />{" "}
            <span id="pourcentage-traite">
              <strong>{frNombre(p.pourcentage)} %</strong> des rapports ont
              quitté la file des workers
            </span>
          </p>
          <dl className="kv">
            <dt>En file</dt>
            <dd>{p.en_file} rapport(s) encore traités par les workers</dd>
            <dt>Attendent une personne</dt>
            <dd>{p.en_attente_humaine} (à revoir ou en erreur)</dd>
            <dt>Terminés</dt>
            <dd>{p.termines} (versés, archivés ou rejetés)</dd>
            <dt>Débit récent</dt>
            <dd>
              {frNombre(p.debit_par_minute)} rapport(s) par minute (moyenne sur{" "}
              {p.fenetre_minutes} min)
            </dd>
            <dt>Temps restant estimé</dt>
            <dd>{tempsRestant(p)}</dd>
            <dt>Plafond d'extractions</dt>
            <dd>
              {p.debit_max === null
                ? "sans plafond"
                : `${p.debit_max} par minute au plus`}
            </dd>
          </dl>
        </>
      )}
    </section>
  );
}

function tempsRestant(p: ProgressionPipeline): string {
  if (p.en_file === 0) return "file vide";
  if (p.reste_minutes === null) {
    return `inconnu : aucun rapport n'est sorti de la file depuis ${p.fenetre_minutes} min`;
  }
  return `environ ${frDuree(p.reste_minutes)}`;
}
