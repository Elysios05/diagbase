// History of a report's extracted values (issues #131, #156): who changed what, when and why.
import { useQuery } from "@tanstack/react-query";
import { api, type SourceChangement } from "../api/client";
import { frDate, valeurTexte } from "../labels";

export const SOURCE_LABELS: Record<SourceChangement, string> = {
  revue: "Revue",
  alias: "Alias",
  fusion: "Fusion",
  relance: "Relance",
  admin: "Administrateur",
};

type Props = {
  rapportId: number;
  /** Changes when the report changes: the history is read again. */
  version: string | null;
};

export function HistoriqueValeurs({ rapportId, version }: Props) {
  const historique = useQuery({
    queryKey: ["rapport", rapportId, "historique", version],
    queryFn: () => api.historiqueValeurs(rapportId),
  });
  if (historique.isPending) return <p className="hint">Chargement…</p>;
  if (historique.isError) {
    return (
      <p role="alert" className="alert">
        {historique.error.message}
      </p>
    );
  }
  if (historique.data.length === 0) {
    return <p className="muted">Aucune valeur modifiée depuis l'extraction.</p>;
  }
  return (
    <div className="table-scroll">
      <table className="data historique-valeurs">
        <thead>
          <tr>
            <th scope="col">Date</th>
            <th scope="col">Champ</th>
            <th scope="col">Ancienne → nouvelle valeur</th>
            <th scope="col">Source</th>
            <th scope="col">Par</th>
            <th scope="col">Motif</th>
          </tr>
        </thead>
        <tbody>
          {historique.data.map((h) => (
            <tr key={h.id}>
              <td>{frDate(h.cree_le)}</td>
              <td title={h.champ}>{h.champ_libelle}</td>
              <td>
                <span className="valeur-avant">{valeurTexte(h.ancienne_valeur)}</span>
                {" → "}
                <strong>{valeurTexte(h.nouvelle_valeur)}</strong>
              </td>
              <td>{SOURCE_LABELS[h.source]}</td>
              <td>{h.utilisateur ?? <span className="muted">automatique</span>}</td>
              <td>{h.motif ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
