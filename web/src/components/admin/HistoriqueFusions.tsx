import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type FusionHistorique } from "../../api/client";
import { frDate } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";
import { DOUBLONS_DIAG_KEY, DOUBLONS_KEY, FUSIONS_KEY } from "./cles";

/** Merge history (most recent first), with an undo button on each merge not yet undone.
 *  The server decides whether a merge can still be undone: its refusal is shown as is. */
export function HistoriqueFusions() {
  const fusions = useQuery({ queryKey: FUSIONS_KEY, queryFn: api.fusions });
  const [annulee, setAnnulee] = useState<FusionHistorique | null>(null);

  return (
    <section
      className="panel historique-fusions"
      id="fusions"
      data-aide="admin-fusions"
      aria-labelledby="titre-fusions"
    >
      <h2 id="titre-fusions">Historique des fusions</h2>
      {annulee && (
        <output className="flash-ok">
          Fusion annulée : {nomEntite(annulee.entite)} n° {annulee.source_id}{" "}
          est rétabli et le n° {annulee.cible_id} a retrouvé son état d'avant la
          fusion.
        </output>
      )}
      <ErreurServeur erreur={fusions.error} />
      {fusions.data && fusions.data.fusions.length === 0 && (
        <p className="muted">Aucune fusion pour le moment.</p>
      )}
      {fusions.data && fusions.data.fusions.length > 0 && (
        <div className="table-scroll">
          <table className="compact">
            <thead>
              <tr>
                <th>Date</th>
                <th>Type</th>
                <th>Supprimé</th>
                <th>Conservé</th>
                <th>Par</th>
                <th>Annulation</th>
              </tr>
            </thead>
            <tbody>
              {fusions.data.fusions.map((f) => (
                <LigneFusion key={f.id} fusion={f} onAnnulee={setAnnulee} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function nomEntite(entite: string): string {
  return entite === "diagnostiqueur" ? "le diagnostiqueur" : "le bien";
}

function decrireBien(id: number, adresse: string | null): string {
  return adresse ? `n° ${id} · ${adresse}` : `n° ${id}`;
}

type LigneProps = {
  fusion: FusionHistorique;
  /** Called with null when an undo starts (an older message would be misleading). */
  onAnnulee: (fusion: FusionHistorique | null) => void;
};

function LigneFusion({ fusion: f, onAnnulee }: LigneProps) {
  const queryClient = useQueryClient();
  const annuler = useMutation({
    mutationFn: () => api.annulerFusion(f.id),
    onMutate: () => onAnnulee(null),
    onSuccess: async (resultat) => {
      onAnnulee(resultat);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: FUSIONS_KEY }),
        queryClient.invalidateQueries({ queryKey: DOUBLONS_KEY }),
        queryClient.invalidateQueries({ queryKey: DOUBLONS_DIAG_KEY }),
      ]);
    },
  });

  function confirmer() {
    const question =
      `Annuler la fusion ${nomEntite(f.entite).replace("le ", "du ")} n° ${f.source_id} dans le n° ${f.cible_id} ? ` +
      "Les deux fiches et leurs diagnostics reviennent exactement à leur état d'avant la fusion.";
    if (window.confirm(question)) annuler.mutate();
  }

  return (
    <tr>
      <td>{frDate(f.fusionne_le)}</td>
      <td>{f.entite === "diagnostiqueur" ? "Diagnostiqueur" : "Bien"}</td>
      <td>{decrireBien(f.source_id, f.source_adresse)}</td>
      <td>{decrireBien(f.cible_id, f.cible_adresse)}</td>
      <td>{f.acteur}</td>
      <td>
        {f.annulee_le ? (
          <span className="muted">
            Annulée le {frDate(f.annulee_le)} par {f.annulee_par}
          </span>
        ) : (
          <button
            type="button"
            className="btn btn-small"
            disabled={annuler.isPending}
            onClick={confirmer}
          >
            Annuler la fusion
          </button>
        )}
        <ErreurServeur erreur={annuler.error} />
      </td>
    </tr>
  );
}
