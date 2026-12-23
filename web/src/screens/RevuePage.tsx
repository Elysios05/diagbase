import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  aliasAConfirmer,
  api,
  type Choix,
  type DecisionIn,
  type Desaccord,
  type EcranRevue,
} from "../api/client";
import { ActionsRevue, type Issue } from "../components/ActionsRevue";
import { LecturesEnDesaccord, type Correction } from "../components/DeuxLectures";
import { ApercuDocument, LienDocument } from "../components/Document";
import { ListeConfiance, PageDocument, champChoisi, useZoneChoisie } from "../components/PageZones";
import { BandeauPassage, usePassageCite } from "../components/PassageCite";
import { ScoreExplique } from "../components/ScoreExplique";
import { useDomaine } from "../domaine";
import { DECISIONS, champLabel, typeLabel, valeurTexte } from "../labels";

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

  // The field chosen in the confidence list and the page shown (#105).
  // Opened from the assistant on a passage (#156): its page first, its zones framed.
  const cite = usePassageCite(id);
  const zone = useZoneChoisie(
    id,
    ecran.data?.positions,
    ecran.data?.confiances,
    cite.page,
    ecran.data?.lectures,
  );

  if (ecran.isPending) return <p className="hint">Chargement…</p>;
  if (ecran.isError) {
    return (
      <p role="alert" className="alert">
        {ecran.error.message}
      </p>
    );
  }
  const r = ecran.data;
  const choisi = champChoisi(zone.champ, r.positions, r.confiances);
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
        <section
          className={r.format === "docx" ? "pdfpane pdfpane-texte" : "pdfpane pdfpane-page"}
          aria-label="Document source"
          data-aide="revue-document"
        >
          <BandeauPassage cite={cite} />
          {r.nb_pages === null ? (
            <ApercuDocument rapportId={r.rapport_id} format={r.format} fichier={r.fichier} />
          ) : (
            <PageDocument
              rapportId={r.rapport_id}
              nbPages={r.nb_pages}
              page={zone.page}
              onPage={zone.setPage}
              choisi={choisi}
              lecture={zone.lecture}
              defiler={zone.clic}
              passage={cite.passage?.zones}
            />
          )}
        </section>
        {/* Word: no page to show, the screen stays as it was (#105). */}
        {r.nb_pages !== null && Object.keys(r.confiances).length > 0 && (
          <section className="confiances" aria-label="Confiance par champ" data-aide="revue-confiance">
            <ListeConfiance
              confiances={r.confiances}
              positions={r.positions}
              choisi={zone.champ}
              onChoisir={zone.choisir}
            />
          </section>
        )}
        <section className="decisions" data-aide="revue-decisions">
          {r.nb_pages === null && (
            <p>
              <LienDocument rapportId={r.rapport_id} format={r.format} />
            </p>
          )}
          <Decisions
            key={r.rapport_id}
            ecran={r}
            verrouille={verrou.isSuccess}
            onVoir={r.nb_pages === null ? undefined : zone.voirLecture}
          />
          <details className="panel">
            <summary>Pourquoi ce rapport est en revue (score expliqué)</summary>
            <ScoreExplique rapportId={r.rapport_id} version={String(r.score)} />
          </details>
        </section>
      </div>
    </>
  );
}

type DecisionsProps = {
  ecran: EcranRevue;
  verrouille: boolean;
  /** Shows the page where a reading is written; absent for a Word document (no page). */
  onVoir?: (champ: string, page: number) => void;
};

function Decisions({ ecran: r, verrouille, onVoir }: DecisionsProps) {
  const queryClient = useQueryClient();
  // The chosen decision of each disagreement, by its position in the list.
  const [choix, setChoix] = useState<Record<number, Choix>>({});
  // Values typed in "every extracted field", by field path ("" = keep the extracted value).
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  // Set once a decision or another action is done: the screen then shows its outcome.
  const [issue, setIssue] = useState<Issue | null>(null);

  function terminer(fait: Issue) {
    setIssue(fait);
    // The queue, the report and the follow-up list have changed: forget the cached copies.
    void queryClient.invalidateQueries({ queryKey: ["revue"] });
    void queryClient.invalidateQueries({ queryKey: ["rapports"] });
    void queryClient.invalidateQueries({ queryKey: ["rapport", r.rapport_id] });
  }

  // Reason typed after the server asked to confirm an alias between two parcels (#82).
  const [motifAlias, setMotifAlias] = useState("");

  const decider = useMutation({
    // `confirmation` is only sent after the server's refusal, with the typed reason.
    mutationFn: (confirmation: string | null) => {
      // flatMap skips a disagreement without a decision (the button waits for all of them).
      const surDesaccords: DecisionIn[] = r.desaccords.flatMap((d, i) => {
        const c = choix[i];
        if (!c) return [];
        const decision: DecisionIn = {
          champ: d.champ,
          choix: c,
          valeur_ia: d.valeur_ia,
          valeur_reference: d.valeur_reference,
        };
        // Only an alias needs the confirmation; the server checks which one is concerned.
        const alias = c === "reference_alias" || c === "ia_alias";
        return [confirmation && alias ? { ...decision, confirmation_alias: confirmation } : decision];
      });
      // A field corrected by hand is one more decision, "manuel", with the typed value.
      const manuelles: DecisionIn[] = Object.entries(saisies)
        .filter(([, valeur]) => valeur.trim() !== "")
        .map(([champ, valeur]) => ({ champ, choix: "manuel", valeur_saisie: valeur.trim() }));
      return api.decider(r.rapport_id, [...surDesaccords, ...manuelles]);
    },
    onSuccess: (res) =>
      terminer({ message: res.message, avertissement: !res.propagation_ok, alias: res.alias_crees }),
  });

  if (issue) {
    return (
      <>
        <Resultat issue={issue} rapportId={r.rapport_id} />
        <ChampsExtraits ecran={r} />
      </>
    );
  }

  if (r.statut !== "REVIEW_REQUIRED") {
    return (
      <>
        <p className="lede">Ce rapport n'est plus en revue.</p>
        <ChampsExtraits ecran={r} />
      </>
    );
  }

  const toutesChoisies = r.desaccords.every((_, i) => choix[i] !== undefined);
  function onSubmit(event: FormEvent) {
    event.preventDefault();
    decider.mutate(null);
  }
  function onConfirmerAlias() {
    decider.mutate(motifAlias.trim());
  }
  const confirmationDemandee = aliasAConfirmer(decider.error);
  const lectures = r.lectures.filter((l) => l.a_trancher);
  const correction: Correction = {
    saisies,
    desactive: !verrouille,
    onSaisir: (champ, valeur) => setSaisies({ ...saisies, [champ]: valeur }),
  };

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
            essai(s) : relancez l'extraction ou rejetez le rapport.
          </p>
          {r.message_erreur && <p className="hint">{r.message_erreur}</p>}
        </>
      ) : (
        <form onSubmit={onSubmit}>
          {lectures.length > 0 && (
            <section data-aide="revue-lectures">
              <h2>
                Deux lectures en désaccord <small>{lectures.length}</small>
              </h2>
              <p className="hint">
                Aucune valeur n'est choisie pour vous : lisez le document, puis reprenez une
                lecture ou saisissez la bonne valeur.
              </p>
              <LecturesEnDesaccord lectures={lectures} correction={correction} onVoir={onVoir} />
            </section>
          )}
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
          <ChampsExtraits
            ecran={r}
            correction={correction}
          />
          {decider.isError && (
            <p role="alert" className="alert">
              {decider.error.message}
            </p>
          )}
          {confirmationDemandee && (
            <div className="stack">
              <label>
                Motif de la confirmation (journalisé)
                <textarea
                  rows={2}
                  value={motifAlias}
                  onChange={(e) => setMotifAlias(e.target.value)}
                />
              </label>
              <div>
                <button
                  type="button"
                  className="btn"
                  disabled={!verrouille || motifAlias.trim() === "" || decider.isPending}
                  onClick={onConfirmerAlias}
                >
                  Confirmer quand même
                </button>
              </div>
            </div>
          )}
          <div className="savebar" data-aide="revue-enregistrer">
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

      <ActionsRevue ecran={r} verrouille={verrouille} onFait={terminer} />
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
  const options = DECISIONS.filter((o) => d.alias_possible || !o.alias);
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
        <p className="hint">Valeur introuvable telle quelle dans le texte du document.</p>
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

/** After a decision or an action: what happened here, and to the other reports (SPEC §6,
 * stage 2). The screen stays on the report; "Rapport suivant" moves on. */
function Resultat({ issue, rapportId }: { issue: Issue; rapportId: number }) {
  const navigate = useNavigate();
  const { domaine } = useDomaine();
  const suivant = useMutation({
    mutationFn: () => api.suivant(rapportId, domaine),
    onSuccess: ({ rapport_id }) => {
      if (rapport_id !== null) navigate(`/revue/${rapport_id}`);
    },
  });
  return (
    <div className="resultat">
      {/* The report itself is saved in every case; the other reports may have failed. */}
      {issue.avertissement ? (
        <p role="alert" className="flash-avertissement">
          {issue.message}
        </p>
      ) : (
        // <output> is announced by screen readers when its text appears (role "status").
        <output className="flash-ok">{issue.message}</output>
      )}
      {issue.alias.length > 0 && (
        <p className="hint">Variante(s) mémorisée(s) : {issue.alias.map(aliasLisible).join(" ; ")}</p>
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

/** Every extracted field, with its excerpt. With `correction`, the fields the server marks
 * `modifiable` get a box to type a new value (sent with the decision, choice "manuel"). */
function ChampsExtraits({ ecran: r, correction }: { ecran: EcranRevue; correction?: Correction }) {
  return (
    <details className="panel" open={r.desaccords.length === 0 && r.raison !== "structure"}>
      <summary>Tous les champs extraits</summary>
      {correction && (
        <p className="hint">
          Saisissez une valeur seulement pour corriger le champ ; laissez vide pour garder la
          valeur extraite.
        </p>
      )}
      <div className="table-scroll">
        <table className="compact">
          <thead>
            <tr>
              <th>Champ</th>
              <th>Valeur extraite</th>
              <th>Extrait du document</th>
              {correction && <th>Corriger</th>}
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
                {correction && (
                  <td>
                    {c.modifiable && (
                      <input
                        aria-label={`Corriger ${champLabel(c.champ)}`}
                        size={14}
                        disabled={correction.desactive}
                        value={correction.saisies[c.champ] ?? ""}
                        onChange={(e) => correction.onSaisir(c.champ, e.target.value)}
                      />
                    )}
                  </td>
                )}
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
