import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import {
  api,
  exportReferenceUrl,
  type EntreeReference,
  type RegistreReference,
} from "../../api/client";
import { useDomaine } from "../../domaine";
import { frDate } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const REFERENCES_KEY = ["admin", "references"];

/** What the state of a registry means for the quality score (#219). */
const ETATS: Record<RegistreReference["etat"], { libelle: string; ton: string }> = {
  officiel: { libelle: "référence chargée", ton: "tone-ok" },
  appris: { libelle: "apprise par la revue", ton: "tone-signal" },
  vide: { libelle: "vide : non vérifié", ton: "tone-signal" },
};

/**
 * Reference learnt in review (#219): when a reviewer validates a document whose diagnostician,
 * supplier, centre or landlord the registry does not know, it enters the registry. The
 * administrator checks those entries here, corrects or removes them, and exports a registry
 * in the format of its CSV file. Loaded entries come from the file: they are only counted.
 */
export function ReferencesApprises() {
  const { domaine } = useDomaine();
  const references = useQuery({
    queryKey: [...REFERENCES_KEY, domaine],
    queryFn: () => api.references(domaine),
  });
  const registres = references.data?.registres ?? [];
  return (
    <section
      className="panel"
      id="references"
      data-aide="admin-references"
      aria-labelledby="titre-references"
    >
      <h2 id="titre-references">Références apprises</h2>
      <p className="hint">
        Sans fichier de référence, un document validé par un relecteur ajoute son
        diagnostiqueur, son bien, son fournisseur, son centre ou son bailleur à la
        référence ; les documents suivants sont comparés à lui. Une référence chargée
        depuis un fichier reste prioritaire.
      </p>
      <ErreurServeur erreur={references.error} />
      {registres.map((r) => (
        <Registre key={r.code} registre={r} />
      ))}
    </section>
  );
}

function Registre({ registre: r }: { registre: RegistreReference }) {
  const etat = ETATS[r.etat];
  return (
    <div className="registre">
      <h3>
        {r.titre} <span className={`badge ${etat.ton}`}>{etat.libelle}</span>
      </h3>
      <p className="muted">
        {r.nb_chargees} chargée(s) depuis {r.fichier}, {r.nb_apprises} apprise(s) par la
        revue.{" "}
        {r.etat === "officiel" && r.nb_apprises > 0 && (
          <>Les entrées apprises ne comptent plus : la référence chargée prime. </>
        )}
        <a href={exportReferenceUrl(r.code)} download>
          Exporter en CSV
        </a>
      </p>
      {r.apprises.length > 0 && (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                {r.colonnes.map((c) => (
                  <th key={c}>{c}</th>
                ))}
                <th>Appris</th>
                <th>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {r.apprises.map((e) => (
                <Entree key={e.id} registre={r} entree={e} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Entree({
  registre: r,
  entree: e,
}: {
  registre: RegistreReference;
  entree: EntreeReference;
}) {
  const queryClient = useQueryClient();
  const [edition, setEdition] = useState(false);
  const [valeurs, setValeurs] = useState<Record<string, string>>(e.valeurs);
  const rafraichir = () => queryClient.invalidateQueries({ queryKey: REFERENCES_KEY });
  const corriger = useMutation({
    mutationFn: () => api.corrigerReference(r.code, e.id, valeurs),
    onSuccess: () => {
      setEdition(false);
      return rafraichir();
    },
  });
  const retirer = useMutation({
    mutationFn: () => api.retirerReference(r.code, e.id),
    onSuccess: rafraichir,
  });
  const cle = e.valeurs[r.cle];

  function onRetirer() {
    const question =
      `Retirer « ${cle} » de la référence apprise ? Les documents déjà versés restent tels ` +
      "quels ; les suivants ne seront plus comparés à cette entrée.";
    if (window.confirm(question)) retirer.mutate();
  }

  function onEnregistrer(event: FormEvent) {
    event.preventDefault();
    corriger.mutate();
  }

  const formulaire = `correction-${r.code}-${e.id}`;
  return (
    <tr>
      {r.colonnes.map((c) => (
        <td key={c}>
          {edition ? (
            <input
              form={formulaire}
              aria-label={c}
              value={valeurs[c] ?? ""}
              onChange={(ev) => setValeurs({ ...valeurs, [c]: ev.target.value })}
            />
          ) : (
            e.valeurs[c]
          )}
        </td>
      ))}
      <td>
        {e.appris_par}
        {e.appris_le && <>, {frDate(e.appris_le)}</>}
        {e.appris_rapport_id !== null && (
          <>
            {" "}
            (<Link to={`/rapports/${e.appris_rapport_id}`}>rapport n° {e.appris_rapport_id}</Link>)
          </>
        )}
      </td>
      <td>
        {edition ? (
          <form id={formulaire} onSubmit={onEnregistrer} className="actions-ligne">
            <button type="submit" className="btn btn-small" disabled={corriger.isPending}>
              Enregistrer
            </button>
            <button
              type="button"
              className="btn btn-small"
              onClick={() => {
                setValeurs(e.valeurs);
                setEdition(false);
              }}
            >
              Annuler
            </button>
          </form>
        ) : (
          <div className="actions-ligne">
            <button type="button" className="btn btn-small" onClick={() => setEdition(true)}>
              Corriger
            </button>
            <button
              type="button"
              className="btn btn-danger btn-small"
              disabled={retirer.isPending}
              onClick={onRetirer}
            >
              Retirer
            </button>
          </div>
        )}
        <ErreurServeur erreur={corriger.error ?? retirer.error} />
      </td>
    </tr>
  );
}
