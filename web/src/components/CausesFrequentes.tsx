import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type Choix, type GroupeCause } from "../api/client";
import { DECISIONS, champLabel } from "../labels";

const REFRESH_MS = 10000;
const MAX_CAUSES = 12; // same as the HTMX queue: the rest are decided report by report

/** The queue grouped by cause, with one decision for every report of a cause. */
export function CausesFrequentes() {
  const queryClient = useQueryClient();
  const triage = useQuery({
    queryKey: ["revue", "triage"],
    queryFn: api.triage,
    refetchInterval: REFRESH_MS,
  });
  const lot = useMutation({
    mutationFn: (v: { cause: GroupeCause; choix: Choix }) => api.decisionLot(v.cause, v.choix),
    // Many reports may have left the queue: re-read it (the queue and the causes).
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["revue"] }),
  });

  if (!triage.data) return null; // the queue itself shows loading and errors
  const { groupes, structure_inexploitable } = triage.data;
  if (groupes.length === 0 && !lot.data) return null;

  return (
    <section className="panel">
      <h2>Causes les plus fréquentes</h2>
      <p className="hint">
        Une même cause bloque souvent plusieurs rapports. Décidez une fois : la décision
        s'applique à tous les rapports de la cause, sauf ceux qu'un collègue a ouverts.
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
      {structure_inexploitable.length > 0 && (
        <p className="hint">
          {structure_inexploitable.length} rapport(s) ont une extraction inexploitable : à
          relancer ou rejeter un par un.
        </p>
      )}
    </section>
  );
}

type LigneProps = { cause: GroupeCause; occupe: boolean; onDecider: (choix: Choix) => void };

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
