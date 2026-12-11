import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type AliasAppris as Alias } from "../../api/client";
import { champLabel, frDate } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const ALIAS_KEY = ["admin", "alias"];

/** Variants remembered by the review ("mémoriser la variante"), with their use count. */
export function AliasAppris() {
  const queryClient = useQueryClient();
  const alias = useQuery({ queryKey: ALIAS_KEY, queryFn: api.alias });
  const supprimer = useMutation({
    mutationFn: (id: number) => api.supprimerAlias(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ALIAS_KEY }),
  });

  function onSupprimer(a: Alias) {
    const question =
      `Supprimer l'alias « ${a.variante} » → « ${a.canonique} » ? Les rapports déjà corrigés ` +
      "restent tels quels ; les prochains ne le seront plus.";
    if (window.confirm(question)) supprimer.mutate(a.id);
  }

  const liste = alias.data?.alias ?? [];
  return (
    <section className="panel" id="alias" data-aide="admin-alias" aria-labelledby="titre-alias">
      <h2 id="titre-alias">
        Alias appris <small>{liste.length}</small>
      </h2>
      <ErreurServeur erreur={alias.error ?? supprimer.error} />
      {alias.data && liste.length === 0 && (
        <p className="muted">
          Aucun alias : ils naissent des décisions de revue « mémoriser la
          variante ».
        </p>
      )}
      {liste.length > 0 && (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Champ</th>
                <th>Variante</th>
                <th>Valeur canonique</th>
                <th className="num">Utilisations</th>
                <th>Créé par</th>
                <th>
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {liste.map((a) => (
                <tr key={a.id}>
                  <td>{champLabel(a.champ)}</td>
                  <td>
                    <mark className="doc">{a.variante}</mark>
                  </td>
                  <td>
                    <mark className="ref">{a.canonique}</mark>
                  </td>
                  <td className="num">{a.nb_utilisations}</td>
                  <td>
                    {a.cree_par}, {frDate(a.cree_le)}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-danger btn-small"
                      disabled={supprimer.isPending}
                      onClick={() => onSupprimer(a)}
                    >
                      Supprimer
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
