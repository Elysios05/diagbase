import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  api,
  type ApercuDiagnostiqueurs,
  type GroupeDiagnostiqueurs,
  type MembreDiagnostiqueur,
  type ResultatFusionDiagnostiqueurs,
} from "../../api/client";
import { ErreurServeur } from "../ErreurServeur";
import { DOUBLONS_DIAG_KEY, FUSIONS_KEY } from "./cles";

const CHAMPS_LABELS: Record<string, string> = {
  organisme_certificateur: "organisme certificateur",
  nom_operateur: "nom de l'opérateur",
};

/** Probable duplicate diagnosticians: one block per group, preview, then confirmation.
 *  Nothing is merged without the administrator clicking "Confirmer la fusion". The undo is in
 *  the merge history (shared with the properties). */
export function DoublonsDiagnostiqueurs() {
  const doublons = useQuery({
    queryKey: DOUBLONS_DIAG_KEY,
    queryFn: api.doublonsDiagnostiqueurs,
  });
  const [fait, setFait] = useState<ResultatFusionDiagnostiqueurs | null>(null);

  return (
    <section
      className="panel"
      id="diagnostiqueurs"
      data-aide="admin-diagnostiqueurs"
      aria-labelledby="titre-diagnostiqueurs"
    >
      <h2 id="titre-diagnostiqueurs">Diagnostiqueurs en double probable</h2>
      {fait && (
        <output className="flash-ok">
          Fusion faite : {fait.deplaces} diagnostic(s) déplacé(s),{" "}
          {fait.fusionnes} fusionné(s). Vous pouvez l'annuler depuis la section
          « Historique des fusions », plus bas.
        </output>
      )}
      <ErreurServeur erreur={doublons.error} />
      {doublons.data && (
        <>
          <p>
            <strong>{doublons.data.nb_groupes}</strong> groupe(s) : même raison
            sociale et même organisme certificateur (le numéro de certification
            n'est pas comparé).
          </p>
          {doublons.data.groupes.length === 0 && (
            <p className="muted">Aucun doublon détecté.</p>
          )}
          {doublons.data.groupes.map((groupe) => (
            <GroupeDiag key={groupe.cle} groupe={groupe} onFait={setFait} />
          ))}
          <p className="hint">
            Rien n'est fusionné automatiquement : l'aperçu dit ce qui sera
            déplacé, puis vous confirmez.
          </p>
        </>
      )}
    </section>
  );
}

type GroupeProps = {
  groupe: GroupeDiagnostiqueurs;
  onFait: (resultat: ResultatFusionDiagnostiqueurs) => void;
};

function decrire(m: MembreDiagnostiqueur): string {
  return `n° ${m.id} · ${m.raison_sociale}`;
}

function GroupeDiag({ groupe, onFait }: GroupeProps) {
  const queryClient = useQueryClient();
  // The server suggests the member with the most diagnostics as the one to keep.
  const [cibleId, setCibleId] = useState(groupe.cible_suggeree_id);
  const [sourceId, setSourceId] = useState(
    groupe.membres.find((m) => m.id !== groupe.cible_suggeree_id)?.id ?? 0,
  );
  const [apercu, setApercu] = useState<ApercuDiagnostiqueurs | null>(null);

  const voir = useMutation({
    mutationFn: () => api.apercuDiagnostiqueurs(sourceId, cibleId),
    onSuccess: setApercu,
  });
  const fusionner = useMutation({
    mutationFn: () => api.fusionnerDiagnostiqueurs(sourceId, cibleId),
    onSuccess: async (resultat) => {
      onFait(resultat);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: DOUBLONS_DIAG_KEY }),
        queryClient.invalidateQueries({ queryKey: FUSIONS_KEY }),
      ]);
    },
  });

  // Another choice makes the preview obsolete.
  function choisir(role: "cible" | "source", id: number) {
    if (role === "cible") setCibleId(id);
    else setSourceId(id);
    setApercu(null);
    voir.reset();
  }

  function confirmer() {
    const question =
      `Fusionner le diagnostiqueur n° ${sourceId} dans le n° ${cibleId} ? ` +
      "Ses diagnostics sont rattachés au diagnostiqueur conservé, puis il est supprimé. " +
      "La fusion pourra être annulée depuis l'historique tant que les données ne changent pas.";
    if (window.confirm(question)) fusionner.mutate();
  }

  const nom = `diag-${groupe.cle}`;
  return (
    <div className="dupgroup">
      <div className="table-scroll">
        <table className="compact">
          <thead>
            <tr>
              <th>Conserver</th>
              <th>Supprimer</th>
              <th>Diagnostiqueur</th>
            </tr>
          </thead>
          <tbody>
            {groupe.membres.map((mb) => (
              <tr key={mb.id}>
                <td>
                  <input
                    type="radio"
                    name={`${nom}-cible`}
                    checked={cibleId === mb.id}
                    onChange={() => choisir("cible", mb.id)}
                    aria-label={`Conserver le diagnostiqueur n° ${mb.id}`}
                  />
                </td>
                <td>
                  <input
                    type="radio"
                    name={`${nom}-source`}
                    checked={sourceId === mb.id}
                    onChange={() => choisir("source", mb.id)}
                    aria-label={`Supprimer le diagnostiqueur n° ${mb.id}`}
                  />
                </td>
                <td>
                  {decrire(mb)}
                  {mb.id === groupe.cible_suggeree_id && (
                    <span className="badge">suggéré</span>
                  )}
                  <span className="bien-meta">
                    Certification {mb.numero_certification} ·{" "}
                    {mb.organisme_certificateur ?? "organisme inconnu"} ·{" "}
                    {mb.nb_diagnostics} diagnostic(s)
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!apercu && (
        <div className="actions-ligne">
          <button
            type="button"
            className="btn btn-small"
            disabled={cibleId === sourceId || voir.isPending}
            onClick={() => voir.mutate()}
          >
            Voir l'aperçu
          </button>
          {cibleId === sourceId && (
            <span className="hint">
              Choisissez deux diagnostiqueurs différents.
            </span>
          )}
        </div>
      )}
      <ErreurServeur erreur={voir.error} />
      {apercu && (
        <div className="apercu-fusion" aria-label="Aperçu de la fusion">
          <h3>
            Aperçu : le n° {apercu.source.id} sera fusionné dans le n°{" "}
            {apercu.cible.id}
          </h3>
          <p>
            {apercu.diagnostics_deplaces} diagnostic(s) déplacé(s),{" "}
            {apercu.diagnostics_fusionnes} fusionné(s) avec un diagnostic
            identique déjà présent (le rapport le plus récent est gardé).
          </p>
          {apercu.champs_completes.length > 0 && (
            <p>
              Champs complétés :{" "}
              {apercu.champs_completes
                .map((c) => CHAMPS_LABELS[c] ?? c)
                .join(", ")}
              .
            </p>
          )}
          {apercu.avertissements.length > 0 && (
            <ul className="avertissements">
              {apercu.avertissements.map((a) => (
                <li key={a} role="alert" className="alert">
                  {a}
                </li>
              ))}
            </ul>
          )}
          <div className="actions-ligne">
            <button
              type="button"
              className="btn btn-primary"
              disabled={fusionner.isPending}
              onClick={confirmer}
            >
              Confirmer la fusion
            </button>
            <button
              type="button"
              className="btn-link"
              disabled={fusionner.isPending}
              onClick={() => setApercu(null)}
            >
              Annuler
            </button>
          </div>
        </div>
      )}
      <ErreurServeur erreur={fusionner.error} />
    </div>
  );
}
