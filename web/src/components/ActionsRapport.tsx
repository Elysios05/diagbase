import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type RapportDetail } from "../api/client";
import { typeLabel } from "../labels";
import { useMoi } from "../useMoi";
import { ErreurServeur } from "./ErreurServeur";

/** After an action the report, the follow-up list and the review queue have changed. */
function useOublierRapport(id: number) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["rapport", id] });
    void queryClient.invalidateQueries({ queryKey: ["rapports"] });
    void queryClient.invalidateQueries({ queryKey: ["revue"] });
  };
}

/** Actions of the detail screen: restart a report in error (#87), reclassify it (#66).
 *  The buttons only follow the role; the server checks it again and may refuse. */
export function ActionsRapport({ rapport: r }: { rapport: RapportDetail }) {
  const moi = useMoi();
  const [fait, setFait] = useState<string | null>(null);
  const role = moi.data?.role;
  const estAdmin = role === "admin";
  const peutReclasser =
    (role === "relecteur" || role === "admin") &&
    (r.statut === "REVIEW_REQUIRED" || r.statut === "ERROR");
  const peutRelancer = estAdmin && r.statut === "ERROR";

  if (fait) {
    return <output className="flash-ok">{fait}</output>;
  }
  if (!peutRelancer && !peutReclasser) return null;
  return (
    <section className="panel">
      <h2>Actions sur le rapport</h2>
      {peutRelancer && <RelanceErreur rapportId={r.id} onFait={setFait} />}
      {peutReclasser && (
        <Reclasser
          rapportId={r.id}
          typeActuel={r.type}
          desactive={false}
          onFait={setFait}
        />
      )}
    </section>
  );
}

type RelanceProps = { rapportId: number; onFait: (message: string) => void };

/** ERROR is never left automatically: an administrator restarts it, with a reason. */
function RelanceErreur({ rapportId: id, onFait }: RelanceProps) {
  const [motif, setMotif] = useState("");
  const oublier = useOublierRapport(id);
  const relancer = useMutation({
    mutationFn: () => api.relancerErreur(id, motif.trim()),
    onSuccess: () => {
      oublier();
      onFait(
        `Rapport n° ${id} relancé : il repart au début de la chaîne de traitement.`,
      );
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (
      window.confirm(
        `Relancer le rapport n° ${id} ? Son extraction et ses compteurs d'essais repartent de zéro.`,
      )
    ) {
      relancer.mutate();
    }
  }

  return (
    <details>
      <summary>Relancer le rapport en erreur</summary>
      <form className="stack" onSubmit={onSubmit}>
        <label>
          Motif de la relance (obligatoire, journalisé)
          <textarea
            required
            rows={2}
            value={motif}
            onChange={(e) => setMotif(e.target.value)}
          />
        </label>
        <ErreurServeur erreur={relancer.error} />
        <div>
          <button
            className="btn btn-primary"
            type="submit"
            disabled={relancer.isPending}
          >
            Relancer
          </button>
        </div>
        <p className="hint">
          Réservé aux administrateurs. L'erreur précédente reste dans le
          journal.
        </p>
      </form>
    </details>
  );
}

type ReclasserProps = {
  rapportId: number;
  typeActuel: string | null;
  desactive: boolean; // review screen: the review lock is not ours
  onFait: (message: string) => void;
};

/** Sends the report back to extraction with the type chosen in the referential. */
export function Reclasser({
  rapportId: id,
  typeActuel,
  desactive,
  onFait,
}: ReclasserProps) {
  const [type, setType] = useState("");
  const [motif, setMotif] = useState("");
  const [ouvert, setOuvert] = useState(false);
  const oublier = useOublierRapport(id);
  // The list is read only once the section is opened (most reports are never reclassified).
  const types = useQuery({
    queryKey: ["types-diagnostic"],
    queryFn: api.typesDiagnostic,
    enabled: ouvert,
    staleTime: Infinity, // the referential does not change while the app runs
  });
  const reclasser = useMutation({
    mutationFn: () => api.reclasser(id, type, motif.trim()),
    onSuccess: () => {
      oublier();
      onFait(
        `Rapport n° ${id} reclassé en « ${typeLabel(type)} » : il repart en extraction.`,
      );
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (
      window.confirm(
        `Reclasser le rapport n° ${id} en « ${typeLabel(type)} » ? L'extraction actuelle sera abandonnée.`,
      )
    ) {
      reclasser.mutate();
    }
  }

  // The current type is not offered: reclassifying means choosing another one.
  const choix = (types.data ?? []).filter((t) => t.code !== typeActuel);
  return (
    <details onToggle={(e) => setOuvert(e.currentTarget.open)}>
      <summary>Reclasser (mauvais type de diagnostic)</summary>
      <form className="stack" onSubmit={onSubmit}>
        <p className="hint">Type détecté : {typeLabel(typeActuel)}.</p>
        <label>
          Nouveau type
          <select
            required
            value={type}
            onChange={(e) => setType(e.target.value)}
          >
            <option value="">— choisir —</option>
            {choix.map((t) => (
              <option key={t.code} value={t.code}>
                {t.libelle}
              </option>
            ))}
          </select>
        </label>
        <label>
          Motif (facultatif, journalisé)
          <input value={motif} onChange={(e) => setMotif(e.target.value)} />
        </label>
        <ErreurServeur erreur={types.error} />
        <ErreurServeur erreur={reclasser.error} />
        <div>
          <button
            className="btn"
            type="submit"
            disabled={desactive || type === "" || reclasser.isPending}
          >
            Reclasser
          </button>
        </div>
      </form>
    </details>
  );
}
