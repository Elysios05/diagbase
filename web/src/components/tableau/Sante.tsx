import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ilYA } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const REFRESH_MS = 30_000;

/** Health check (public route) and the workers' heartbeat.
 *
 *  The heartbeat age is shown as is, without judging it: deciding when a silent worker is
 *  an alert belongs to the server (issue #35, delay to be chosen by Alexandre). When that
 *  alert exists in the API, show it here, above the heartbeat line. */
export function Sante({ battementS }: { battementS: number | null }) {
  const sante = useQuery({
    queryKey: ["sante"],
    queryFn: api.sante,
    refetchInterval: REFRESH_MS,
  });

  return (
    <section className="panel" aria-labelledby="titre-sante">
      <h2 id="titre-sante">Santé du système</h2>
      <ErreurServeur erreur={sante.error} />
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
    </section>
  );
}
