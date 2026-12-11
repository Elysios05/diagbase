import { useQuery } from "@tanstack/react-query";
import { api, type AlerteWorker } from "../../api/client";
import { ilYA } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const REFRESH_MS = 30_000;

type Props = {
  battementS: number | null;
  alertes: AlerteWorker[];
  delaiMinutes: number;
};

/** Health check (public route), silent-worker alerts and the workers' heartbeat.
 *
 *  Deciding when a silent worker is an alert belongs to the server (pipeline/alerte.py,
 *  delay set in Administration → Réglages): the screen only shows its sentences. */
export function Sante({ battementS, alertes, delaiMinutes }: Props) {
  const sante = useQuery({
    queryKey: ["sante"],
    queryFn: api.sante,
    refetchInterval: REFRESH_MS,
  });

  return (
    <section className="panel" aria-labelledby="titre-sante" data-aide="tableau-sante">
      <h2 id="titre-sante">Santé du système</h2>
      <ErreurServeur erreur={sante.error} />
      {alertes.length > 0 && (
        <ul className="alertes-workers" aria-label="Workers silencieux">
          {alertes.map((a) => (
            <li key={a.worker} className="flash-avertissement">
              <span className="badge tone-danger">Worker silencieux</span>{" "}
              {a.message}
            </li>
          ))}
        </ul>
      )}
      <dl className="kv">
        <dt>Serveur et base</dt>
        <dd>
          {sante.data ? (
            <>
              <span className="badge tone-ok">
                {sante.data.statut === "ok" ? "OK" : sante.data.statut}
              </span>{" "}
              version {sante.data.version}
            </>
          ) : sante.isError ? (
            <span className="badge tone-danger">injoignable</span>
          ) : (
            "…"
          )}
        </dd>
        <dt>Dernier battement des workers</dt>
        <dd>{battementS === null ? "jamais reçu" : ilYA(battementS)}</dd>
      </dl>
      <p className="hint">
        Un worker est signalé s'il ne donne plus signe de vie depuis plus de{" "}
        {delaiMinutes} minute(s).
      </p>
    </section>
  );
}
