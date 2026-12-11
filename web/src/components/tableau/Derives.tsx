import type { AlerteDerive } from "../../api/client";
import { frDate, frNombre, typeLabel } from "../../labels";

type Props = { alertes: AlerteDerive[]; seuilPoints: number };

/** Score drift alerts (quality/derive.py): one per diagnostic type or firm whose recent mean
 *  score dropped by at least the threshold. The explanation is the server's sentence. */
export function Derives({ alertes, seuilPoints }: Props) {
  return (
    <section className="panel" aria-labelledby="titre-derives" data-aide="tableau-derives">
      <h2 id="titre-derives">Dérive des scores</h2>
      {alertes.length === 0 ? (
        <p>Aucune dérive détectée.</p>
      ) : (
        <ul className="alertes-derive">
          {alertes.map((a) => (
            <li key={`${a.dimension}-${a.valeur}`} className="alerte-derive">
              <p className="alerte-titre">
                <span className="badge tone-signal">
                  −{frNombre(a.baisse_points)} points
                </span>{" "}
                <strong>
                  {a.dimension === "type"
                    ? `Type de diagnostic : ${typeLabel(a.valeur)}`
                    : `Diagnostiqueur : ${a.valeur}`}
                </strong>
              </p>
              <p>{a.message}</p>
              <p className="hint">
                Scores récents du {frDate(a.depuis)} au {frDate(a.jusqua)}.
              </p>
            </li>
          ))}
        </ul>
      )}
      <p className="hint">
        Pour chaque type de diagnostic et chaque diagnostiqueur, le score moyen des
        derniers rapports est comparé à celui des rapports précédents (premier
        score de chaque rapport, avant toute correction). Une alerte apparaît
        dès une baisse de {frNombre(seuilPoints)} points.
      </p>
    </section>
  );
}
