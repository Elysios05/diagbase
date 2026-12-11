import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, ApiError, type ResultatStandardisation } from "../../api/client";
import { champLabel } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

/** Replace one spelling by another everywhere: preview the number of rows, then apply. */
export function Standardisation() {
  const queryClient = useQueryClient();
  const champs = useQuery({
    queryKey: ["admin", "standardisation"],
    queryFn: api.champsStandardisables,
  });
  const [champ, setChamp] = useState("");
  const [variante, setVariante] = useState("");
  const [canonique, setCanonique] = useState("");
  // The preview belongs to the exact values it was computed for.
  const [apercu, setApercu] = useState<ResultatStandardisation | null>(null);
  const [fait, setFait] = useState<ResultatStandardisation | null>(null);
  // Reason required by the server to rewrite a cadastral reference into a different one.
  const [motif, setMotif] = useState("");

  const champChoisi = champ || champs.data?.champs[0] || "";

  const previsualiser = useMutation({
    mutationFn: () =>
      api.standardiser(
        champChoisi,
        variante.trim(),
        canonique.trim(),
        false,
        motif.trim() || null,
      ),
    onSuccess: (res) => {
      setApercu(res);
      setFait(null);
    },
  });
  const appliquer = useMutation({
    mutationFn: () =>
      api.standardiser(
        champChoisi,
        variante.trim(),
        canonique.trim(),
        true,
        motif.trim() || null,
      ),
    onSuccess: async (res) => {
      setFait(res);
      setApercu(null);
      // A new alias may have been created.
      await queryClient.invalidateQueries({ queryKey: ["admin", "alias"] });
    },
  });

  function modifier(setter: (v: string) => void, valeur: string) {
    setter(valeur);
    setApercu(null);
    setMotif("");
  }

  // 409: the server asks for a confirmation with a reason (two different parcels).
  const erreur = previsualiser.error ?? appliquer.error;
  const motifDemande =
    (erreur instanceof ApiError && erreur.status === 409) || motif !== "";

  function onPrevisualiser(event: FormEvent) {
    event.preventDefault();
    previsualiser.mutate();
  }

  function onAppliquer() {
    if (!apercu) return;
    const question =
      `Remplacer « ${variante.trim()} » par « ${canonique.trim()} » dans ` +
      `${apercu.lignes_concernees} ligne(s) (${champLabel(champChoisi)}) ?`;
    if (window.confirm(question)) appliquer.mutate();
  }

  return (
    <section
      className="panel"
      id="standardisation"
      data-aide="admin-standardisation"
      aria-labelledby="titre-standardisation"
    >
      <h2 id="titre-standardisation">Standardiser une valeur</h2>
      <form className="stack" onSubmit={onPrevisualiser}>
        <label>
          Champ
          <select
            value={champChoisi}
            onChange={(e) => modifier(setChamp, e.target.value)}
          >
            {champs.data?.champs.map((c) => (
              <option key={c} value={c}>
                {champLabel(c)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Écriture à remplacer
          <input
            required
            value={variante}
            onChange={(e) => modifier(setVariante, e.target.value)}
          />
        </label>
        <label>
          Écriture retenue
          <input
            required
            value={canonique}
            onChange={(e) => modifier(setCanonique, e.target.value)}
          />
        </label>
        {motifDemande && (
          <label>
            Motif de la confirmation (journalisé)
            <input value={motif} onChange={(e) => setMotif(e.target.value)} />
          </label>
        )}
        <div className="actions-ligne">
          <button
            className="btn"
            type="submit"
            disabled={previsualiser.isPending}
          >
            Prévisualiser
          </button>
          {apercu && (
            <button
              type="button"
              className="btn btn-primary"
              disabled={apercu.lignes_concernees === 0 || appliquer.isPending}
              onClick={onAppliquer}
            >
              Appliquer à {apercu.lignes_concernees} ligne(s)
            </button>
          )}
        </div>
      </form>
      {apercu && (
        <output className="flash-ok">
          Aperçu : {apercu.lignes_concernees} ligne(s) seraient modifiées («{" "}
          {variante.trim()} » → « {canonique.trim()} »).
        </output>
      )}
      {fait && (
        <output className="flash-ok">
          {fait.lignes_concernees} ligne(s) standardisée(s) ; un alias corrigera
          aussi les prochains rapports.
        </output>
      )}
      <ErreurServeur erreur={champs.error ?? erreur} />
      <p className="hint">
        L'application crée aussi un alias pour que les prochains rapports
        suivent.
      </p>
    </section>
  );
}
