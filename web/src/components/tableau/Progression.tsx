import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type ProgressionPipeline } from "../../api/client";
import { frDuree, frNombre } from "../../labels";
import { useMoi } from "../../useMoi";
import { ErreurServeur } from "../ErreurServeur";

const PROGRESSION_KEY = ["tableau", "progression"];
const REFRESH_MS = 5000; // the workers move reports every few seconds

/** Pipeline progress (issue #56): what the workers have left, how fast, how long. */
export function Progression() {
  const moi = useMoi();
  const progression = useQuery({
    queryKey: PROGRESSION_KEY,
    queryFn: api.progression,
    refetchInterval: REFRESH_MS,
  });
  const p = progression.data;

  return (
    <section className="panel" aria-labelledby="titre-progression">
      <h2 id="titre-progression">Progression de la pipeline</h2>
      <ErreurServeur erreur={progression.error} />
      {p && (
        <>
          <p className="progression">
            <progress value={p.pourcentage} max={100} aria-labelledby="pourcentage-traite" />{" "}
            <span id="pourcentage-traite">
              <strong>{frNombre(p.pourcentage)} %</strong> des rapports ont quitté la file des
              workers
            </span>
          </p>
          <dl className="kv">
            <dt>En file</dt>
            <dd>{p.en_file} rapport(s) encore traités par les workers</dd>
            <dt>Attendent une personne</dt>
            <dd>{p.en_attente_humaine} (à revoir ou en erreur)</dd>
            <dt>Terminés</dt>
            <dd>{p.termines} (versés, archivés ou rejetés)</dd>
            <dt>Débit récent</dt>
            <dd>
              {frNombre(p.debit_par_minute)} rapport(s) par minute (moyenne sur {p.fenetre_minutes}{" "}
              min)
            </dd>
            <dt>Temps restant estimé</dt>
            <dd>{tempsRestant(p)}</dd>
            <dt>Plafond d'extractions</dt>
            <dd>{p.debit_max === null ? "sans plafond" : `${p.debit_max} par minute au plus`}</dd>
          </dl>
          {moi.data?.role === "admin" && <ReglageDebit actuel={p.debit_max} />}
        </>
      )}
    </section>
  );
}

function tempsRestant(p: ProgressionPipeline): string {
  if (p.en_file === 0) return "file vide";
  if (p.reste_minutes === null) {
    return `inconnu : aucun rapport n'est sorti de la file depuis ${p.fenetre_minutes} min`;
  }
  return `environ ${frDuree(p.reste_minutes)}`;
}

/** Administrators set the cap on extractions started per minute (0 = no cap). The server
 *  checks the role and journals the change (before → after), like the quality threshold. */
function ReglageDebit({ actuel }: { actuel: number | null }) {
  const queryClient = useQueryClient();
  const [debit, setDebit] = useState<string | null>(null); // null: not edited yet
  const [message, setMessage] = useState<string | null>(null);

  const enregistrer = useMutation({
    mutationFn: (valeur: number) => api.enregistrerDebit(valeur),
    onSuccess: async (res) => {
      const apres = res.debit_extractions_minute;
      setMessage(
        apres === null
          ? "Plafond retiré : les extractions ne sont plus limitées."
          : `Plafond enregistré : ${apres} extraction(s) par minute au plus.`,
      );
      setDebit(null);
      await queryClient.invalidateQueries({ queryKey: PROGRESSION_KEY });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (debit !== null) enregistrer.mutate(Number(debit));
  }

  return (
    <form className="stack reglage-debit" onSubmit={onSubmit}>
      {message && <output className="flash-ok">{message}</output>}
      <ErreurServeur erreur={enregistrer.error} />
      <label>
        Extractions lancées par minute au plus (0 = sans plafond)
        <input
          type="number"
          min={0}
          required
          value={debit ?? String(actuel ?? 0)}
          onChange={(e) => setDebit(e.target.value)}
        />
      </label>
      <div>
        <button className="btn" type="submit" disabled={debit === null || enregistrer.isPending}>
          Enregistrer le plafond
        </button>
      </div>
      <p className="hint">
        Limite les appels à l'IA pendant un gros arriéré. Chaque changement est journalisé (avant →
        après).
      </p>
    </form>
  );
}
