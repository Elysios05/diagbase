// The assistant (issues #133, #156): one question, answered only from a source (a section of
// the guide, a passage of a report, or a SQL query). Used by the "Assistant" page and at the
// bottom of the help panel. The conversation lives in the component: nothing is stored.
import { useMutation } from "@tanstack/react-query";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import {
  api,
  type ReponseAssistant,
  type RouteAssistant,
  type SourceAssistant,
} from "../api/client";
import { RefusAffiche, ResultatRequete } from "../components/ResultatRequete";
import { useDomaine } from "../domaine";
import { typeLabel } from "../labels";

export const ROUTES: { route: RouteAssistant; libelle: string; lieu: string }[] = [
  { route: "documents", libelle: "Documents", lieu: "les documents" },
  { route: "aide", libelle: "Aide", lieu: "le guide utilisateur" },
  { route: "sql", libelle: "Chiffres", lieu: "la base (requête chiffrée)" },
];

type Echange = {
  cle: number;
  question: string;
  reponse?: ReponseAssistant;
  erreur?: string;
};

type Props = {
  /** Smaller layout, for the help panel. */
  compact?: boolean;
};

export function Assistant({ compact = false }: Props) {
  // useId: the panel and the page may both be shown; their ids must not collide.
  const prefixe = useId();
  const [question, setQuestion] = useState("");
  const [echanges, setEchanges] = useState<Echange[]>([]);
  // Figures are counted in the domain chosen in the header (« Tous »: real estate).
  const { domaine } = useDomaine();
  const demande = useMutation({
    mutationFn: (v: { cle: number; question: string; route?: RouteAssistant }) =>
      api.assistant(v.question, v.route, domaine),
    onSuccess: (reponse, v) => mettreAJour(v.cle, { reponse }),
    onError: (erreur, v) => mettreAJour(v.cle, { erreur: erreur.message }),
  });

  function mettreAJour(cle: number, champs: Partial<Echange>) {
    setEchanges((liste) => liste.map((e) => (e.cle === cle ? { ...e, ...champs } : e)));
  }

  function poser(texte: string, route?: RouteAssistant) {
    const cle = Date.now();
    setEchanges((liste) => [...liste, { cle, question: texte }]);
    demande.mutate({ cle, question: texte, route });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const texte = question.trim();
    if (!texte || demande.isPending) return;
    poser(texte);
    setQuestion("");
  }

  const champId = `${prefixe}-question`;
  return (
    <div className={compact ? "assistant assistant-compact" : "assistant"}>
      {echanges.length > 0 && (
        <ol className="assistant-conversation" aria-label="Conversation" aria-live="polite">
          {echanges.map((e) => (
            <li key={e.cle} className="assistant-echange">
              <p className="assistant-question">
                <span className="sr-only">Vous : </span>
                {e.question}
              </p>
              {e.erreur && (
                <p role="alert" className="alert">
                  {e.erreur}
                </p>
              )}
              {!e.reponse && !e.erreur && <p className="hint">Recherche…</p>}
              {e.reponse && (
                <Reponse
                  reponse={e.reponse}
                  prefixe={`${prefixe}-${e.cle}`}
                  occupe={demande.isPending}
                  onRoute={(route) => poser(e.question, route)}
                  onReformuler={setQuestion}
                />
              )}
            </li>
          ))}
        </ol>
      )}
      <form className="assistant-form" onSubmit={onSubmit} data-aide="assistant-champ">
        <label htmlFor={champId}>{compact ? "Demandez à l'assistant" : "Votre question"}</label>
        <textarea
          id={champId}
          rows={compact ? 2 : 3}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends, Shift+Enter goes to the next line (as in a chat).
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder="Ex. : Que dit le rapport n° 12 sur les termites ? · Comment exporter ?"
        />
        <div className="actions-ligne">
          <button className="btn btn-primary" type="submit" disabled={demande.isPending}>
            Demander
          </button>
          {echanges.length > 0 && (
            <button
              type="button"
              className="btn-link"
              disabled={demande.isPending}
              onClick={() => setEchanges([])}
            >
              Effacer la conversation
            </button>
          )}
        </div>
      </form>
    </div>
  );
}

type ReponseProps = {
  reponse: ReponseAssistant;
  /** Prefix of the sources' ids (the sentences link to them). */
  prefixe: string;
  occupe: boolean;
  onRoute: (route: RouteAssistant) => void;
  onReformuler: (question: string) => void;
};

function Reponse({ reponse: r, prefixe, occupe, onRoute, onReformuler }: ReponseProps) {
  const lieu = ROUTES.find((x) => x.route === r.route)?.lieu ?? r.route;
  const idSource = (n: number) => `${prefixe}-source-${n}`;
  return (
    <div className="assistant-reponse" data-aide="assistant-reponse">
      <p className="assistant-route">
        J'ai cherché dans {lieu} ({r.raison}).
      </p>
      <fieldset className="assistant-changer">
        <legend className="hint">Chercher plutôt dans :</legend>
        {ROUTES.map((x) => (
          <button
            key={x.route}
            type="button"
            className="chip"
            aria-pressed={x.route === r.route}
            disabled={occupe || x.route === r.route}
            onClick={() => onRoute(x.route)}
          >
            {x.libelle}
          </button>
        ))}
      </fieldset>

      {r.mode === "sql" ? (
        <Chiffres reponse={r} onReformuler={onReformuler} />
      ) : r.mode === "redige" ? (
        <div className="assistant-redige">
          {r.phrases.map((p, i) => (
            <p key={i}>
              {p.texte}{" "}
              {p.citations.map((n) => (
                <Citation key={n} numero={n} cible={idSource(n)} />
              ))}
            </p>
          ))}
          {r.phrases_retirees > 0 && (
            <p className="hint">
              {r.phrases_retirees} phrase(s) sans source ont été retirées de la réponse.
            </p>
          )}
        </div>
      ) : (
        <p className={r.trouve ? undefined : "muted"}>{r.message}</p>
      )}

      {r.sources.length > 0 && (
        <ol className="assistant-sources" aria-label="Sources">
          {r.sources.map((s) => (
            <Source key={s.numero} source={s} id={idSource(s.numero)} />
          ))}
        </ol>
      )}
    </div>
  );
}

/** "[2]" after a sentence: brings source 2 into view and gives it the focus. */
function Citation({ numero, cible }: { numero: number; cible: string }) {
  return (
    <button
      type="button"
      className="assistant-citation"
      aria-label={`Voir la source ${numero}`}
      onClick={() => {
        const el = document.getElementById(cible);
        el?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
        el?.focus({ preventScroll: true });
      }}
    >
      [{numero}]
    </button>
  );
}

function Source({ source: s, id }: { source: SourceAssistant; id: string }) {
  const versRevue = s.lien.startsWith("/revue/");
  return (
    <li id={id} tabIndex={-1} className="assistant-source">
      <p className="assistant-source-titre">
        <span className="assistant-numero">[{s.numero}]</span>{" "}
        {s.type === "passage" ? (
          <>
            <strong>{s.fichier ?? `Rapport n° ${s.rapport_id}`}</strong>
            {s.type_diagnostic && <> · {typeLabel(s.type_diagnostic)}</>}
            {s.page !== null && <> · page {s.page}</>}
          </>
        ) : (
          <strong>{s.titre}</strong>
        )}
      </p>
      <blockquote className="excerpt">{surligner(s.extrait, s.surlignes)}</blockquote>
      <Link to={s.lien}>
        {s.type === "guide"
          ? "Lire cette section du guide"
          : versRevue
            ? `Ouvrir dans la revue, page ${s.page}`
            : `Ouvrir le rapport n° ${s.rapport_id}, page ${s.page}`}
      </Link>
    </li>
  );
}

/** Answer of the "Chiffres" route: the same display as the Questions screen. */
function Chiffres({
  reponse: r,
  onReformuler,
}: {
  reponse: ReponseAssistant;
  onReformuler: (question: string) => void;
}) {
  const params = new URLSearchParams({ q: r.question });
  if (r.requete?.requete_id) params.set("requete", String(r.requete.requete_id));
  return (
    <>
      {r.requete && (
        <ResultatRequete reponse={r.requete} onReformuler={onReformuler} />
      )}
      {r.refus && <RefusAffiche refus={r.refus} />}
      {!r.requete && !r.refus && <p className="muted">{r.message}</p>}
      <p>
        <Link to={`/questions?${params}`}>Ouvrir dans Questions</Link>
        <span className="hint"> (autres écritures, mode expert, historique)</span>
      </p>
    </>
  );
}

/** The extract with its highlighted words. The server gives `[debut, fin]` offsets counted in
 *  characters (Python): `Array.from` counts the same way, even past the basic plane. The text
 *  is only ever put in the page as text, never as HTML. */
export function surligner(extrait: string, surlignes: [number, number][]): ReactNode[] {
  const car = Array.from(extrait);
  const out: ReactNode[] = [];
  let pos = 0;
  for (const [debut, fin] of [...surlignes].sort((a, b) => a[0] - b[0])) {
    if (debut < pos || fin <= debut) continue; // overlapping or empty: skipped
    if (debut > pos) out.push(car.slice(pos, debut).join(""));
    out.push(<mark key={debut}>{car.slice(debut, fin).join("")}</mark>);
    pos = fin;
  }
  if (pos < car.length) out.push(car.slice(pos).join(""));
  return out;
}
