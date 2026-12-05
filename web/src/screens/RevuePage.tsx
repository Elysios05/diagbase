import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  api,
  pdfUrl,
  type Choix,
  type Desaccord,
  type EcranRevue,
  type ResultatRevue,
} from "../api/client";
import { ScoreExplique } from "../components/ScoreExplique";
import { champLabel, typeLabel, valeurTexte } from "../labels";

// The four decisions of SPEC §6 (same wording as the HTMX review screen).
const OPTIONS: { choix: Choix; libelle: string; aide: string; alias: boolean }[] = [
  {
    choix: "reference_alias",
    libelle: "Garder la référence et mémoriser la variante",
    aide: "Ce rapport et les suivants écrits de la même façon seront corrigés.",
    alias: true,
  },
  {
    choix: "reference",
    libelle: "Garder la référence, ici seulement",
    aide: "Erreur ponctuelle du document.",
    alias: false,
  },
  {
    choix: "ia_alias",
    libelle: "Garder le document et corriger la référence",
    aide: "La référence était mal écrite ; les rapports suivants en profitent.",
    alias: true,
  },
  {
    choix: "ia",
    libelle: "Garder le document, ici seulement",
    aide: "Le critère est neutralisé pour ce seul rapport.",
    alias: false,
  },
];

/** Review of one report: one decision per disagreement, under the review lock. */
export function RevuePage() {
  const id = Number(useParams().id);
  const queryClient = useQueryClient();
  const ecran = useQuery({ queryKey: ["revue", id], queryFn: () => api.ecranRevue(id) });

  // The lock (one report, one reviewer) is taken by the server when the screen opens.
  // `mutate` is stable, so the effect runs once per report (twice in dev: StrictMode
  // replays effects, which is harmless here since taking one's own lock again is allowed).
  const verrou = useMutation({
    mutationFn: (v: { rapportId: number; reprendre: boolean }) =>
      api.verrouiller(v.rapportId, v.reprendre),
    onSuccess: (_data, v) => queryClient.invalidateQueries({ queryKey: ["revue", v.rapportId] }),
  });
  const { mutate: prendreVerrou, reset: oublierVerrou } = verrou;
  useEffect(() => {
    oublierVerrou(); // forget the lock of the previous report ("next report" keeps this screen)
    prendreVerrou({ rapportId: id, reprendre: false });
  }, [id, prendreVerrou, oublierVerrou]);

  if (ecran.isPending) return <p className="hint">Chargement…</p>;
  if (ecran.isError) {
    return (
      <p role="alert" className="alert">
        {ecran.error.message}
      </p>
    );
  }
  const r = ecran.data;
  return (
    <>
      <p className="crumbs">
        <Link to="/revue">Revue</Link> / rapport n° {r.rapport_id} ·{" "}
        <Link to={`/rapports/${r.rapport_id}`}>détail et journal</Link>
      </p>
      <h1>
        {r.fichier} <small>score {r.score ?? "—"}/100</small>
      </h1>

      {verrou.isError && (
        <div role="alert" className="alert">
          <p>Impossible de prendre le verrou de revue : {verrou.error.message}.</p>
          {r.verrou_par && r.statut === "REVIEW_REQUIRED" && (
            <p>
              Vous pouvez consulter ce rapport ; pour décider à sa place,{" "}
              <button type="button" className="btn-link" onClick={() => verrou.mutate({ rapportId: id, reprendre: true })}>
                reprendre le verrou
              </button>{" "}
              (la reprise est journalisée).
            </p>
          )}
        </div>
      )}

      <div className="workspace">
        <section className="pdfpane" aria-label="Document source">
          {/* No sandbox: a sandboxed iframe cannot show the browser's PDF viewer. The PDF comes
              from our own server (same origin). */}
          {/* oxlint-disable-next-line react/iframe-missing-sandbox */}
          <iframe src={`${pdfUrl(r.rapport_id)}#view=FitH`} title={`PDF du rapport ${r.fichier}`} />
        </section>
        <section className="decisions">
          <p>
            <a href={pdfUrl(r.rapport_id)} target="_blank" rel="noopener">
              Ouvrir le PDF dans un nouvel onglet
            </a>
          </p>
          <Decisions key={r.rapport_id} ecran={r} verrouille={verrou.isSuccess} />
          <details className="panel">
            <summary>Pourquoi ce rapport est en revue (score expliqué)</summary>
            <ScoreExplique rapportId={r.rapport_id} version={String(r.score)} />
          </details>
          <ChampsExtraits ecran={r} />
        </section>
      </div>
    </>
  );
}

type DecisionsProps = { ecran: EcranRevue; verrouille: boolean };

function Decisions({ ecran: r, verrouille }: DecisionsProps) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  // The chosen decision of each disagreement, by its position in the list.
  const [choix, setChoix] = useState<Record<number, Choix>>({});

  const decider = useMutation({
    mutationFn: () =>
      api.decider(
        r.rapport_id,
        // flatMap skips a disagreement without a decision (the button waits for all of them).
        r.desaccords.flatMap((d, i) => {
          const c = choix[i];
          return c
            ? [{ champ: d.champ, choix: c, valeur_ia: d.valeur_ia, valeur_reference: d.valeur_reference }]
            : [];
        }),
      ),
    // The queue and the report have changed: forget the cached copies.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["revue"] }),
  });
  const liberer = useMutation({
    mutationFn: () => api.liberer(r.rapport_id),
    onSuccess: () => navigate("/revue"),
  });

  if (decider.data) return <Resultat resultat={decider.data} />;

  if (r.statut !== "REVIEW_REQUIRED") {
    return <p className="lede">Ce rapport n'est plus en revue.</p>;
  }

  const toutesChoisies = r.desaccords.every((_, i) => choix[i] !== undefined);
  function onSubmit(event: FormEvent) {
    event.preventDefault();
    decider.mutate();
  }

  return (
    <>
      {r.erreurs_bloquantes.length > 0 && (
        <div className="bloquantes">
          <h2>Ce qui bloque</h2>
          <ul>
            {r.erreurs_bloquantes.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      )}

      {r.raison === "structure" ? (
        <>
          <p className="lede">
            L'extraction n'a pas produit de données exploitables après {r.retry_structure}{" "}
            essai(s).
          </p>
          {r.message_erreur && <p className="hint">{r.message_erreur}</p>}
        </>
      ) : (
        <form onSubmit={onSubmit}>
          {r.desaccords.length > 0 ? (
            <h2>
              Désaccords avec la référence <small>{r.desaccords.length}</small>
            </h2>
          ) : (
            <p className="lede">
              Aucun désaccord avec la référence : enregistrer renvoie le rapport au contrôle
              qualité.
            </p>
          )}
          {r.desaccords.map((d, i) => (
            <DesaccordChoix
              key={`${d.champ}-${i}`}
              desaccord={d}
              index={i}
              choix={choix[i]}
              desactive={!verrouille}
              onChoisir={(c) => setChoix({ ...choix, [i]: c })}
            />
          ))}
          {decider.isError && (
            <p role="alert" className="alert">
              {decider.error.message}
            </p>
          )}
          <div className="savebar">
            <button
              className="btn btn-primary"
              type="submit"
              disabled={!verrouille || !toutesChoisies || decider.isPending}
            >
              Enregistrer la décision
            </button>
            {!verrouille && <span className="hint">Il faut le verrou de revue pour décider.</span>}
          </div>
        </form>
      )}

      <div className="sideactions">
        {verrouille && (
          <button
            type="button"
            className="btn-link"
            disabled={liberer.isPending}
            onClick={() => liberer.mutate()}
          >
            Libérer sans décider
          </button>
        )}
        <p className="hint">
          Forcer la validation, corriger un champ à la main, relancer ou rejeter :{" "}
          <a href={`/revue/${r.rapport_id}`}>ancien écran de revue</a>.
        </p>
      </div>
    </>
  );
}

type DesaccordProps = {
  desaccord: Desaccord;
  index: number;
  choix: Choix | undefined;
  desactive: boolean;
  onChoisir: (choix: Choix) => void;
};

/** One disagreement: document value vs reference value, PDF excerpt, the decisions. */
function DesaccordChoix({ desaccord: d, index, choix, desactive, onChoisir }: DesaccordProps) {
  // "Remember the variant" only exists for fields that accept aliases (names, bodies…).
  const options = OPTIONS.filter((o) => d.alias_possible || !o.alias);
  return (
    <fieldset className="desaccord">
      <legend>{champLabel(d.champ)}</legend>
      <div className="compare">
        <div>
          <span className="side">Document</span>
          <mark className="doc">{d.valeur_ia ?? "—"}</mark>
        </div>
        <div>
          <span className="side">Référence</span>
          <mark className="ref">{d.valeur_reference ?? "—"}</mark>
        </div>
      </div>
      {d.extrait ? (
        <blockquote className="excerpt">{d.extrait}</blockquote>
      ) : (
        <p className="hint">Valeur introuvable telle quelle dans le texte du PDF.</p>
      )}
      <div className="choices">
        {options.map((o) => (
          <label key={o.choix} className="choice">
            <input
              type="radio"
              name={`choix-${index}`}
              value={o.choix}
              checked={choix === o.choix}
              disabled={desactive}
              onChange={() => onChoisir(o.choix)}
            />
            <span>
              {o.libelle}
              <small>{o.aide}</small>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** After saving: what happened here, and to the other reports (SPEC §6, stage 2). */
function Resultat({ resultat }: { resultat: ResultatRevue }) {
  const navigate = useNavigate();
  const suivant = useMutation({
    mutationFn: () => api.suivant(resultat.rapport_id),
    onSuccess: ({ rapport_id }) => {
      if (rapport_id !== null) navigate(`/revue/${rapport_id}`);
    },
  });
  return (
    <div className="resultat">
      {/* Stage 1 is saved in every case; stage 2 (other reports) may have failed. */}
      {resultat.propagation_ok ? (
        // <output> is announced by screen readers when its text appears (role "status").
        <output className="flash-ok">{resultat.message}</output>
      ) : (
        <p role="alert" className="flash-avertissement">
          {resultat.message}
        </p>
      )}
      {resultat.alias_crees.length > 0 && (
        <p className="hint">
          Variante(s) mémorisée(s) : {resultat.alias_crees.map(aliasLisible).join(" ; ")}
        </p>
      )}
      {suivant.data?.rapport_id === null ? (
        <p>
          La file de revue est vide. <Link to="/revue">Retour à la file</Link>
        </p>
      ) : (
        <button
          type="button"
          className="btn btn-primary"
          disabled={suivant.isPending}
          onClick={() => suivant.mutate()}
        >
          Rapport suivant
        </button>
      )}
    </div>
  );
}

/** "diagnostiqueur.raison_sociale : « A » → « B »" -> "diagnostiqueur : « A » → « B »". */
function aliasLisible(alias: string): string {
  const [champ = "", ...reste] = alias.split(" : ");
  return `${champLabel(champ).toLowerCase()} ${reste.join(" : ")}`;
}

/** Every extracted field, with its excerpt: read-only here. */
function ChampsExtraits({ ecran: r }: { ecran: EcranRevue }) {
  return (
    <details className="panel" open={r.desaccords.length === 0 && r.raison !== "structure"}>
      <summary>Tous les champs extraits</summary>
      <div className="table-scroll">
        <table className="compact">
          <thead>
            <tr>
              <th>Champ</th>
              <th>Valeur extraite</th>
              <th>Extrait du PDF</th>
            </tr>
          </thead>
          <tbody>
            {r.champs.map((c) => (
              <tr key={c.champ} className={c.en_desaccord ? "disagree" : undefined}>
                <td>{champLabel(c.champ)}</td>
                <td>
                  {c.champ === "type_diagnostic" ? typeLabel(String(c.valeur ?? "")) : valeurTexte(c.valeur)}
                </td>
                <td className="wrap">{c.extrait ? <q>{c.extrait}</q> : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {r.extrait_justificatif && (
        <p className="hint">
          Extrait justificatif retenu par l'extraction : <q>{r.extrait_justificatif}</q>
        </p>
      )}
      {r.alertes.length > 0 && (
        <p className="hint">Alertes de l'extraction : {r.alertes.join(" ; ")}</p>
      )}
    </details>
  );
}
