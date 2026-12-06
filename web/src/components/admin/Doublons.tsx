import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  api,
  type ApercuFusion,
  type BienDoublon,
  type FicheBien,
  type ResultatFusion,
} from "../../api/client";
import {
  champLabel,
  frJour,
  TYPE_BIEN_LABELS,
  typeLabel,
  valeurTexte,
} from "../../labels";
import { ErreurServeur } from "../ErreurServeur";
import { DOUBLONS_KEY, FUSIONS_KEY } from "./cles";
import { HistoriqueFusions } from "./HistoriqueFusions";

const GROUPES_AFFICHES = 20; // same limit as the HTMX page

/** Probable duplicate properties: the measure first, then one merge form per group. */
export function Doublons() {
  const doublons = useQuery({ queryKey: DOUBLONS_KEY, queryFn: api.doublons });
  const [fait, setFait] = useState<ResultatFusion | null>(null);

  return (
    <section className="panel" id="doublons" aria-labelledby="titre-doublons">
      <h2 id="titre-doublons">Biens en double probable</h2>
      {fait && (
        <output className="flash-ok">
          Fusion faite : {fait.deplaces} diagnostic(s) déplacé(s),{" "}
          {fait.fusionnes} fusionné(s). Groupes de doublons :{" "}
          {fait.groupes_avant} → {fait.groupes_apres}.
        </output>
      )}
      <ErreurServeur erreur={doublons.error} />
      {doublons.data && (
        <>
          <p>
            <strong>{doublons.data.nb_groupes}</strong> groupe(s) concernant{" "}
            {doublons.data.nb_biens_concernes} bien(s) sur{" "}
            {doublons.data.nb_biens} (mesure avant correction).
          </p>
          {doublons.data.groupes.length === 0 && (
            <p className="muted">Aucun doublon détecté.</p>
          )}
          {doublons.data.groupes.slice(0, GROUPES_AFFICHES).map((groupe) => (
            // The ids of a group never change while it is shown: a stable key.
            <GroupeDoublon
              key={groupe.map((b) => b.id).join("-")}
              groupe={groupe}
              onFait={setFait}
            />
          ))}
          <p className="hint">
            Rien n'est fusionné automatiquement : l'aperçu montre le bien
            conservé avant et après, puis vous confirmez.
          </p>
        </>
      )}
      <HistoriqueFusions />
    </section>
  );
}

type GroupeProps = {
  groupe: BienDoublon[];
  onFait: (resultat: ResultatFusion) => void;
};

/** One group: choose the property to keep and the one to remove, preview, confirm. */
function GroupeDoublon({ groupe, onFait }: GroupeProps) {
  const queryClient = useQueryClient();
  // The server sends groups of two properties at least: keep the first, remove the second.
  const [cibleId, setCibleId] = useState(groupe[0]?.id ?? 0);
  const [sourceId, setSourceId] = useState(groupe[1]?.id ?? 0);
  const [apercu, setApercu] = useState<ApercuFusion | null>(null);

  const voir = useMutation({
    mutationFn: () => api.apercuFusion(sourceId, cibleId),
    onSuccess: setApercu,
  });
  const fusionner = useMutation({
    mutationFn: () => api.fusionner(sourceId, cibleId),
    onSuccess: async (resultat) => {
      onFait(resultat);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: DOUBLONS_KEY }),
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
      `Fusionner le bien n° ${sourceId} dans le n° ${cibleId} ? ` +
      "Ses diagnostics sont rattachés au bien conservé, puis il est supprimé. " +
      "La fusion pourra être annulée tant que ces biens ne sont pas modifiés.";
    if (window.confirm(question)) fusionner.mutate();
  }

  const nom = `groupe-${groupe.map((b) => b.id).join("-")}`;
  return (
    <div className="dupgroup">
      <div className="table-scroll">
        <table className="compact">
          <thead>
            <tr>
              <th>Conserver</th>
              <th>Supprimer</th>
              <th>Bien</th>
            </tr>
          </thead>
          <tbody>
            {groupe.map((b) => (
              <tr key={b.id}>
                <td>
                  <input
                    type="radio"
                    name={`${nom}-cible`}
                    checked={cibleId === b.id}
                    onChange={() => choisir("cible", b.id)}
                    aria-label={`Conserver le bien n° ${b.id}`}
                  />
                </td>
                <td>
                  <input
                    type="radio"
                    name={`${nom}-source`}
                    checked={sourceId === b.id}
                    onChange={() => choisir("source", b.id)}
                    aria-label={`Supprimer le bien n° ${b.id}`}
                  />
                </td>
                <td>
                  n° {b.id} · {b.adresse}, {b.code_postal} {b.ville}
                  <span className="bien-meta">
                    Lot {b.lot ?? "—"} · {b.nb_diagnostics} diagnostic(s)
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
            <span className="hint">Choisissez deux biens différents.</span>
          )}
        </div>
      )}
      <ErreurServeur erreur={voir.error} />
      {apercu && (
        <ApercuAvantApres
          apercu={apercu}
          occupe={fusionner.isPending}
          onConfirmer={confirmer}
          onAnnuler={() => setApercu(null)}
        />
      )}
      <ErreurServeur erreur={fusionner.error} />
    </div>
  );
}

const CHAMPS_FICHE = [
  "adresse",
  "code_postal",
  "ville",
  "lot",
  "type_bien",
  "annee_construction",
  "surface",
  "reference_cadastrale",
] as const;

function texteChamp(
  fiche: FicheBien,
  champ: (typeof CHAMPS_FICHE)[number],
): string {
  const valeur = fiche[champ];
  if (champ === "surface" && typeof valeur === "number")
    return `${valeurTexte(valeur)} m²`;
  if (champ === "annee_construction" && typeof valeur === "number")
    return String(valeur);
  if (champ === "type_bien" && typeof valeur === "string")
    return TYPE_BIEN_LABELS[valeur] ?? valeur;
  return valeurTexte(valeur);
}

type ApercuProps = {
  apercu: ApercuFusion;
  occupe: boolean;
  onConfirmer: () => void;
  onAnnuler: () => void;
};

/** The kept property before and after the merge, and what becomes of each diagnostic. */
function ApercuAvantApres({
  apercu: a,
  occupe,
  onConfirmer,
  onAnnuler,
}: ApercuProps) {
  const completes = new Set(a.champs_completes);
  return (
    <div className="apercu-fusion" aria-label="Aperçu de la fusion">
      <h3>
        Aperçu : le bien n° {a.source.id} sera fusionné dans le n°{" "}
        {a.cible_avant.id}
      </h3>
      <div className="table-scroll">
        <table className="compact">
          <thead>
            <tr>
              <th>Champ</th>
              <th>Conservé, avant</th>
              <th>Conservé, après</th>
              <th>Bien supprimé (n° {a.source.id})</th>
            </tr>
          </thead>
          <tbody>
            {CHAMPS_FICHE.map((champ) => {
              const complete = completes.has(`bien.${champ}`);
              return (
                <tr key={champ} className={complete ? "change" : undefined}>
                  <th scope="row">{champLabel(`bien.${champ}`)}</th>
                  <td>{texteChamp(a.cible_avant, champ)}</td>
                  <td>
                    {texteChamp(a.cible_apres, champ)}
                    {complete && (
                      <span className="badge tone-ok">complété</span>
                    )}
                  </td>
                  <td>{texteChamp(a.source, champ)}</td>
                </tr>
              );
            })}
            <tr>
              <th scope="row">Diagnostics</th>
              <td>{a.cible_avant.nb_diagnostics}</td>
              <td>{a.cible_apres.nb_diagnostics}</td>
              <td>{a.source.nb_diagnostics}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        {a.deplaces} diagnostic(s) déplacé(s), {a.fusionnes} fusionné(s) avec un
        diagnostic identique déjà présent (le rapport le plus récent est gardé).
      </p>
      {a.diagnostics.length > 0 && (
        <ul className="diagnostics-fusion">
          {a.diagnostics.map((d) => (
            <li key={d.id}>
              {typeLabel(d.type_diagnostic)} du {frJour(d.date_visite)} (rapport
              n° {d.rapport_id}){" : "}
              {d.action === "deplace"
                ? "déplacé"
                : `fusionné, rapport n° ${d.rapport_conserve_id} conservé`}
            </li>
          ))}
        </ul>
      )}
      <div className="actions-ligne">
        <button
          type="button"
          className="btn btn-primary"
          disabled={occupe}
          onClick={onConfirmer}
        >
          Confirmer la fusion
        </button>
        <button
          type="button"
          className="btn-link"
          disabled={occupe}
          onClick={onAnnuler}
        >
          Annuler
        </button>
      </div>
    </div>
  );
}
