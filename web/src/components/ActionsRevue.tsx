import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api, type EcranRevue } from "../api/client";
import { Reclasser } from "./ActionsRapport";

/** What the screen shows once an action is done (it stays on the report, SPEC §6). */
export type Issue = {
  message: string;
  avertissement: boolean; // true: done, but something went wrong on the side (propagation)
  alias: string[]; // variants remembered by the decision
};

type Props = {
  ecran: EcranRevue;
  verrouille: boolean; // the review lock is ours: the server refuses the actions otherwise
  onFait: (issue: Issue) => void;
};

/** The actions besides the decisions: force, reject, reclassify, re-extract, release the lock. */
export function ActionsRevue({ ecran: r, verrouille, onFait }: Props) {
  const navigate = useNavigate();
  const id = r.rapport_id;
  const [motifForce, setMotifForce] = useState("");
  const [motifRejet, setMotifRejet] = useState("");

  const forcer = useMutation({
    mutationFn: () => api.forcer(id, motifForce.trim()),
    onSuccess: (res) =>
      onFait({ message: res.message, avertissement: false, alias: [] }),
  });
  const relancer = useMutation({
    mutationFn: () => api.relancer(id),
    onSuccess: () =>
      onFait({
        message: `Rapport n° ${id} relancé en extraction.`,
        avertissement: false,
        alias: [],
      }),
  });
  const rejeter = useMutation({
    mutationFn: () => api.rejeter(id, motifRejet.trim()),
    onSuccess: () =>
      onFait({
        message: `Rapport n° ${id} rejeté.`,
        avertissement: false,
        alias: [],
      }),
  });
  const liberer = useMutation({
    mutationFn: () => api.liberer(id),
    onSuccess: () => navigate("/revue"),
  });

  const occupe =
    forcer.isPending ||
    relancer.isPending ||
    rejeter.isPending ||
    liberer.isPending;
  const desactive = !verrouille || occupe;

  // Forcing, re-extracting and rejecting cannot be undone from the screen: the browser asks first.
  function onRelancer() {
    if (
      window.confirm(
        `Relancer l'extraction du rapport n° ${id} ? L'extraction actuelle sera abandonnée.`,
      )
    ) {
      relancer.mutate();
    }
  }
  function onForcer(event: FormEvent) {
    event.preventDefault();
    if (
      window.confirm(
        `Forcer la validation du rapport n° ${id} ? Il sera versé malgré son score.`,
      )
    ) {
      forcer.mutate();
    }
  }
  function onRejeter(event: FormEvent) {
    event.preventDefault();
    if (window.confirm(`Rejeter le rapport n° ${id} ? Rien ne sera versé.`)) {
      rejeter.mutate();
    }
  }

  return (
    <div className="sideactions" data-aide="revue-actions">
      <h2>Autres actions</h2>
      {r.raison !== "structure" && (
        <details>
          <summary>Forcer la validation</summary>
          <form className="stack" onSubmit={onForcer}>
            <label>
              Motif (obligatoire, journalisé)
              <textarea
                required
                minLength={5}
                rows={2}
                value={motifForce}
                onChange={(e) => setMotifForce(e.target.value)}
              />
            </label>
            <Erreur mutation={forcer} />
            <div>
              <button className="btn" type="submit" disabled={desactive}>
                Valider malgré le score
              </button>
            </div>
            <p className="hint">
              Les erreurs techniques (date absente, unité inconnue…) bloquent
              toujours le versement. Forcer accepte aussi les verdicts illisibles
              laissés vides : ils sont versés vides, et le journal le précise.
            </p>
          </form>
        </details>
      )}

      <details>
        <summary>Rejeter le rapport</summary>
        <form className="stack" onSubmit={onRejeter}>
          <label>
            Motif du rejet
            <input
              required
              minLength={3}
              value={motifRejet}
              onChange={(e) => setMotifRejet(e.target.value)}
            />
          </label>
          <Erreur mutation={rejeter} />
          <div>
            <button
              className="btn btn-danger"
              type="submit"
              disabled={desactive}
            >
              Rejeter ce rapport
            </button>
          </div>
          <p className="hint">
            Rien n'est versé. Le fichier pourra être redéposé.
          </p>
        </form>
      </details>

      <Reclasser
        rapportId={id}
        typeActuel={r.type}
        desactive={desactive}
        onFait={(message) => onFait({ message, avertissement: false, alias: [] })}
      />

      <div className="actions-ligne">
        <button
          type="button"
          className="btn"
          disabled={desactive}
          onClick={onRelancer}
        >
          Relancer l'extraction
        </button>
        <button
          type="button"
          className="btn-link"
          disabled={desactive}
          onClick={() => liberer.mutate()}
        >
          Libérer sans décider
        </button>
      </div>
      <Erreur mutation={relancer} />
      <Erreur mutation={liberer} />
    </div>
  );
}

/** The server's refusal, word for word (missing lock, reason too short…). */
function Erreur({
  mutation,
}: {
  mutation: { isError: boolean; error: Error | null };
}) {
  if (!mutation.isError || !mutation.error) return null;
  return (
    <p role="alert" className="alert">
      {mutation.error.message}
    </p>
  );
}
