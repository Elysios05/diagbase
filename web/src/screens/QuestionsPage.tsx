import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import {
  api,
  champDomaine,
  refusDe,
  type DemandeExport,
  type EntreeHistorique,
  type Filtre,
  type ReponseRequete,
  type VarianteIn,
} from "../api/client";
import { ChampQuestion } from "../components/ChampQuestion";
import { FiltresExpert } from "../components/FiltresExpert";
import { RefusAffiche, ResultatRequete } from "../components/ResultatRequete";
import { IMMOBILIER, useDomaine } from "../domaine";
import { frDate } from "../labels";
import { useMoi } from "../useMoi";

// Real estate examples (« Tous » and Immobilier), same as the HTMX page. The other domains
// show the examples given by the server (`/api/requetes/schema?domaine=`).
const EXEMPLES = [
  "Quels DPE sont classés F ou G ?",
  "Diagnostics électricité avec anomalies à Valbrune",
  "Combien de diagnostics expirent dans 3 mois ?",
  "Amiante présente par ville",
];

/** What the user asked for: a question, expert filters, or the replay of an earlier query. */
type Demande =
  | { genre: "question"; question: string; variantes?: VarianteIn[] }
  | { genre: "expert"; filtres: Filtre[] }
  | { genre: "rejeu"; requeteId: number };

function executer(d: Demande, domaine: string | null): Promise<ReponseRequete> {
  switch (d.genre) {
    case "question":
      return api.question(d.question, d.variantes, domaine);
    case "expert":
      return api.expert(d.filtres, domaine);
    case "rejeu":
      return api.rejouer(d.requeteId);
  }
}

/** The export of a query the server did not keep (a visitor's): the same question or filters
 *  are run again. A replay always has its number, so it needs nothing here. */
function exportDe(d: Demande | undefined, domaine: string | null): DemandeExport | undefined {
  if (d?.genre === "question") {
    return {
      question: d.question,
      variantes_retenues: d.variantes ?? null,
      ...champDomaine(domaine),
    };
  }
  if (d?.genre === "expert") return { filtres: d.filtres, ...champDomaine(domaine) };
  return undefined;
}

/** Questions screen: ask in French (or with filters), see what was understood and the rows. */
export function QuestionsPage() {
  const { domaine } = useDomaine();
  // key: another domain starts a fresh screen (no answer of the previous domain left shown).
  return <Questions key={domaine ?? ""} domaine={domaine} />;
}

function Questions({ domaine }: { domaine: string | null }) {
  const queryClient = useQueryClient();
  // Expert filters are built on the real estate view only (server rule): hidden elsewhere.
  const immobilier = domaine === null || domaine === IMMOBILIER;
  // Every kind of query goes through one mutation: the screen shows its last answer.
  const requete = useMutation({
    mutationFn: (d: Demande) => executer(d, domaine),
    // Accepted or refused, every query is journaled: the history changes.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["requetes", "historique"] }),
  });

  // Opened from the assistant ("Ouvrir dans Questions"): `?q=` fills the question, and
  // `?requete=` replays the very same SQL (no new translation); without it, the question is
  // asked. Done once: the ref survives the second run of effects in development.
  const [params] = useSearchParams();
  const [question, setQuestion] = useState(() => params.get("q") ?? "");
  const ouverte = useRef(false);
  const { mutate } = requete;
  useEffect(() => {
    if (ouverte.current) return;
    ouverte.current = true;
    const requeteId = Number(params.get("requete"));
    const q = params.get("q")?.trim();
    if (Number.isInteger(requeteId) && requeteId > 0) mutate({ genre: "rejeu", requeteId });
    else if (q) mutate({ genre: "question", question: q });
  }, [params, mutate]);

  function poser(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) requete.mutate({ genre: "question", question: question.trim() });
  }

  const exemples = useExemples(domaine, immobilier);
  const refus = refusDe(requete.error);
  return (
    <>
      <h1>Interroger la base</h1>
      <div className="questions">
        <div className="questions-principal">
          <form className="panel stack" onSubmit={poser} data-aide="questions-champ">
            <label htmlFor="question">Votre question</label>
            <ChampQuestion valeur={question} onChange={setQuestion} />
            <div className="actions-ligne">
              <button className="btn btn-primary" type="submit" disabled={requete.isPending}>
                Poser la question
              </button>
              {requete.isPending && <span className="hint">Traduction et exécution…</span>}
            </div>
            <p className="hint">
              Exemples :{" "}
              {exemples.map((e) => (
                <button key={e} type="button" className="chip" onClick={() => setQuestion(e)}>
                  {e}
                </button>
              ))}
            </p>
          </form>

          {immobilier && (
            <details className="panel" data-aide="questions-expert">
              <summary>Mode expert : filtres sans IA</summary>
              <FiltresExpert
                occupe={requete.isPending}
                onFiltrer={(filtres) => requete.mutate({ genre: "expert", filtres })}
              />
            </details>
          )}

          <div aria-live="polite">
            {requete.data && (
              <ResultatRequete
                reponse={requete.data}
                onVariantes={(variantes) =>
                  requete.mutate({
                    genre: "question",
                    question: requete.data.question ?? question,
                    variantes,
                  })
                }
                onReformuler={setQuestion}
                exportSansNumero={exportDe(requete.variables, domaine)}
              />
            )}
            {refus && <RefusAffiche refus={refus} />}
            {requete.isError && !refus && (
              <p role="alert" className="alert">
                {requete.error.message}
              </p>
            )}
          </div>
        </div>

        <HistoriqueRequetes
          domaine={domaine}
          occupe={requete.isPending}
          onRejouer={(id) => requete.mutate({ genre: "rejeu", requeteId: id })}
        />
      </div>
    </>
  );
}

/** Example questions: the fixed real estate ones, or those the server gives for the domain. */
function useExemples(domaine: string | null, immobilier: boolean): string[] {
  const schema = useQuery({
    queryKey: ["requetes", "schema", domaine],
    queryFn: () => api.schemaRequetes(domaine),
    enabled: !immobilier,
  });
  if (immobilier) return EXEMPLES;
  return schema.data?.exemples ?? [];
}

type HistoriqueProps = {
  domaine: string | null;
  occupe: boolean;
  onRejouer: (requeteId: number) => void;
};

/** The user's last queries (of the chosen domain); an accepted one can be replayed with the
 *  very same SQL. */
function HistoriqueRequetes({ domaine, occupe, onRejouer }: HistoriqueProps) {
  const moi = useMoi();
  const connecte = moi.data?.authentifie === true;
  // A visitor has no history (issue #135): nothing to ask the server.
  const historique = useQuery({
    queryKey: ["requetes", "historique", domaine],
    queryFn: () => api.historique(domaine),
    enabled: connecte,
  });
  if (moi.data && !connecte) {
    return (
      <aside className="panel historique" aria-label="Historique" data-aide="questions-historique">
        <h2>Historique</h2>
        <p className="muted">
          <Link to="/connexion">Connectez-vous</Link> pour garder l'historique de vos questions et
          les rejouer.
        </p>
      </aside>
    );
  }
  return (
    <aside className="panel historique" aria-label="Historique" data-aide="questions-historique">
      <h2>Historique</h2>
      {historique.isError && (
        <p role="alert" className="alert">
          {historique.error.message}
        </p>
      )}
      {historique.data && historique.data.requetes.length === 0 && (
        <p className="muted">Vos questions apparaîtront ici.</p>
      )}
      <ul>
        {historique.data?.requetes.map((h) => (
          <EntreeHistoriqueLigne key={h.id} entree={h} occupe={occupe} onRejouer={onRejouer} />
        ))}
      </ul>
    </aside>
  );
}

type EntreeProps = { entree: EntreeHistorique; occupe: boolean; onRejouer: (id: number) => void };

function EntreeHistoriqueLigne({ entree: h, occupe, onRejouer }: EntreeProps) {
  return (
    <li>
      <span className="q">{h.question || "—"}</span>
      <span className="meta">
        {frDate(h.horodatage)} · {h.accepte ? `${h.nb_lignes ?? 0} ligne(s)` : "refusée"}
      </span>
      {h.accepte && (
        <button
          type="button"
          className="btn-link"
          disabled={occupe}
          aria-label={`Rejouer le même SQL (requête n° ${h.id})`}
          onClick={() => onRejouer(h.id)}
        >
          Rejouer le même SQL
        </button>
      )}
    </li>
  );
}
