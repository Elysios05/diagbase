import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import {
  api,
  type Choix,
  type GroupeCause,
  type GroupeIllisible,
} from "../api/client";
import { useDomaine } from "../domaine";
import { DECISIONS, champLabel } from "../labels";

const REFRESH_MS = 10000;
const MAX_CAUSES = 12; // same as the HTMX queue: the rest are decided report by report

/** The queue grouped by cause, with one decision for every report of a cause. */
export function CausesFrequentes() {
  const queryClient = useQueryClient();
  const { domaine } = useDomaine();
  const triage = useQuery({
    queryKey: ["revue", "triage", domaine],
    queryFn: () => api.triage(domaine),
    refetchInterval: REFRESH_MS,
  });
  const lot = useMutation({
    mutationFn: (v: { cause: GroupeCause; choix: Choix }) =>
      api.decisionLot(v.cause, v.choix),
    // Many reports may have left the queue: re-read it (the queue and the causes).
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["revue"] }),
  });

  if (!triage.data) return null; // the queue itself shows loading and errors
  const { groupes, verdicts_illisibles, structure_inexploitable } = triage.data;
  if (groupes.length === 0 && verdicts_illisibles.length === 0 && !lot.data)
    return null;

  return (
    <section className="panel" data-aide="revue-causes">
      <h2>Causes les plus fréquentes</h2>
      <p className="hint">
        Une même cause bloque souvent plusieurs rapports. Décidez une fois : la
        décision s'applique à tous les rapports de la cause, sauf ceux qu'un
        collègue a ouverts.
      </p>
      {lot.data && <output className="flash-ok">{lot.data.message}</output>}
      {lot.isError && (
        <p role="alert" className="alert">
          {lot.error.message}
        </p>
      )}
      {groupes.length > 0 && (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Champ</th>
                <th>Dans le document</th>
                <th>Dans la référence</th>
                <th className="num">Rapports</th>
                <th>Décision pour toute la cause</th>
              </tr>
            </thead>
            <tbody>
              {groupes.slice(0, MAX_CAUSES).map((g) => (
                <LigneCause
                  key={`${g.champ}|${g.valeur_ia}|${g.valeur_reference}`}
                  cause={g}
                  occupe={lot.isPending}
                  onDecider={(choix) => lot.mutate({ cause: g, choix })}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {verdicts_illisibles.length > 0 && (
        <VerdictsIllisibles groupes={verdicts_illisibles} />
      )}
      {structure_inexploitable.length > 0 && (
        <p className="hint">
          {structure_inexploitable.length} rapport(s) ont une extraction
          inexploitable : à relancer ou rejeter un par un.
        </p>
      )}
    </section>
  );
}

type LigneProps = {
  cause: GroupeCause;
  occupe: boolean;
  onDecider: (choix: Choix) => void;
};

function LigneCause({ cause: g, occupe, onDecider }: LigneProps) {
  const options = DECISIONS.filter((o) => g.alias_possible || !o.alias);
  const [choix, setChoix] = useState<Choix>(options[0]?.choix ?? "reference");

  // A decision on many reports at once: the browser asks first.
  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const question = `Appliquer cette décision aux ${g.nb} rapport(s) de la cause « ${champLabel(g.champ)} » ?`;
    if (window.confirm(question)) onDecider(choix);
  }

  return (
    <tr>
      <td>{champLabel(g.champ)}</td>
      <td>
        <mark className="doc">{g.valeur_ia ?? "—"}</mark>
      </td>
      <td>
        <mark className="ref">{g.valeur_reference ?? "—"}</mark>
      </td>
      <td className="num">
        {g.nb}
        {g.verrouilles > 0 && (
          <small className="muted">
            {" "}
            ({g.verrouilles} ouvert{g.verrouilles > 1 ? "s" : ""})
          </small>
        )}
      </td>
      <td>
        <form className="inline" onSubmit={onSubmit}>
          <select
            aria-label={`Décision pour ${champLabel(g.champ)}`}
            value={choix}
            onChange={(e) => {
              const option = options.find((o) => o.choix === e.target.value);
              if (option) setChoix(option.choix);
            }}
          >
            {options.map((o) => (
              <option key={o.choix} value={o.choix}>
                {o.libelle}
              </option>
            ))}
          </select>
          <button className="btn btn-small" type="submit" disabled={occupe}>
            Appliquer à {g.nb}
          </button>
        </form>
      </td>
    </tr>
  );
}

/** Verdicts left empty because they were unreadable on the scan: no batch decision here,
 *  each one has to be read on its own document (the server offers none either). */
function VerdictsIllisibles({ groupes }: { groupes: GroupeIllisible[] }) {
  return (
    <div className="illisibles">
      <h3>Résultat illisible sur le scan, à lire sur le document</h3>
      <p className="hint">
        Pas de décision groupée pour cette cause : ouvrez chaque rapport et lisez
        le résultat sur le document. Un verdict simple (classe énergie, présence
        d'amiante…) se saisit avec « Corriger ». Un verdict dans une liste (point
        de contrôle, matériau…) n'a pas de case « Corriger » : relancez
        l'extraction, forcez la validation ou rejetez le rapport.
      </p>
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              <th>Champ</th>
              <th className="num">Rapports</th>
              <th>À ouvrir</th>
            </tr>
          </thead>
          <tbody>
            {groupes.map((g) => (
              <tr key={g.champ}>
                <td>{champLabel(g.champ)}</td>
                <td className="num">{g.nb}</td>
                <td>
                  <ul className="liens-rapports">
                    {g.rapports.map((id) => (
                      <li key={id}>
                        <Link to={`/revue/${id}`}>n° {id}</Link>
                      </li>
                    ))}
                  </ul>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
