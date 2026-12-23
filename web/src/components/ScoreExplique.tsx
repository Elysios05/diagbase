import { useQuery } from "@tanstack/react-query";
import {
  api,
  type CritereExplique,
  type ScoreExplique as Score,
} from "../api/client";
import { frNombre } from "../labels";

type Props = {
  rapportId: number;
  /** Changes when the report is re-scored: part of the cache key, so the explanation follows. */
  version: string | null;
};

/**
 * Explained quality score: why the report got this score, criterion by criterion.
 * The explanation is computed by the server (diagbase/quality/explication.py); the screen
 * only shows it, so it can never disagree with the stored score.
 */
export function ScoreExplique({ rapportId, version }: Props) {
  const query = useQuery({
    queryKey: ["rapport", rapportId, "score", version],
    queryFn: () => api.score(rapportId),
  });

  if (query.isPending) return <p className="hint">Chargement du score…</p>;
  // 409 = no score yet, or a score that can no longer be explained: the server says why.
  if (query.isError) return <p className="hint">{query.error.message}</p>;
  return <Explication score={query.data} />;
}

function Explication({ score }: { score: Score }) {
  const tone = score.valide ? "ok" : "signal";
  return (
    <div className="score">
      <div className="score-tete">
        <p className={`score-valeur tone-${tone}`}>
          {score.score}
          <span>/100</span>
        </p>
        <div>
          <p className="score-synthese">{score.synthese}</p>
          <Jauge score={score.score} seuil={score.seuil} />
        </div>
      </div>

      {score.non_verifie_registre.length > 0 && (
        <NonVerifie entites={score.non_verifie_registre} />
      )}

      {score.erreurs_bloquantes.length > 0 && (
        <div className="bloquantes">
          <h3>Erreurs bloquantes</h3>
          <p className="hint">
            Elles empêchent la validation quel que soit le score.
          </p>
          <ul>
            {score.erreurs_bloquantes.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      )}

      <h3>Critère par critère</h3>
      <ol className="criteres">
        {score.criteres.map((c) => (
          <Critere key={c.code} critere={c} />
        ))}
      </ol>

      <table className="compact calcul">
        <caption className="sr-only">Calcul du score</caption>
        <tbody>
          <tr>
            <th scope="row">Points des critères</th>
            <td className="num">{frNombre(score.total_criteres)}</td>
          </tr>
          {score.penalites.map((p) => (
            <tr key={p.motif}>
              <th scope="row">Pénalité : {p.motif}</th>
              <td className="num">−{p.points}</td>
            </tr>
          ))}
          {score.ajustement !== 0 && (
            <tr>
              <th scope="row">{score.ajustement_motif}</th>
              <td className="num">
                {score.ajustement > 0 ? "+" : "−"}
                {frNombre(Math.abs(score.ajustement))}
              </td>
            </tr>
          )}
          <tr className="total">
            <th scope="row">Score</th>
            <td className="num">{score.score}/100</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** No registry to check these entities against (empty, or the entity is new to a registry
 *  learnt in review, #219): said plainly, never hidden behind a good score. */
export function NonVerifie({ entites }: { entites: string[] }) {
  return (
    <div className="non-verifie" role="note">
      <h3>Non vérifié contre un registre</h3>
      <p>
        {entites.join(", ")} : aucune référence pour le comparer. Ce contrôle ne compte pas
        dans le score ; les autres s'appliquent normalement. Une validation par un relecteur
        l'ajoutera à la référence apprise.
      </p>
    </div>
  );
}

/** Horizontal bar: the score, with a mark at the threshold. */
function Jauge({ score, seuil }: { score: number; seuil: number }) {
  return (
    <div className="jauge" aria-hidden="true">
      <div className="jauge-remplie" style={{ width: `${score}%` }} />
      <div
        className="jauge-seuil"
        style={{ left: `${seuil}%` }}
        title={`Seuil ${seuil}`}
      />
    </div>
  );
}

function Critere({ critere: c }: { critere: CritereExplique }) {
  if (!c.applicable) {
    return (
      <li className="critere muted">
        <div className="critere-tete">
          <strong>{c.libelle}</strong>
          <span>non applicable</span>
        </div>
        <p>{c.raison}</p>
      </li>
    );
  }
  const part = c.poids_effectif > 0 ? (100 * c.points) / c.poids_effectif : 0;
  return (
    <li className={`critere${c.points_perdus > 0 ? " perdu" : ""}`}>
      <div className="critere-tete">
        <strong>{c.libelle}</strong>
        <span className="num">
          {frNombre(c.points)} / {frNombre(c.poids_effectif)} pts
        </span>
      </div>
      <div className="barre" aria-hidden="true">
        <div style={{ width: `${part}%` }} />
      </div>
      <p>{c.raison}</p>
      {c.champs_en_cause.length > 0 && (
        <p className="champs">
          Champs en cause :{" "}
          {/* The server gives each field's readable label (diagbase/quality/libelles.py). */}
          {c.champs_en_cause_libelles.map((libelle) => (
            <span key={libelle} className="tag">
              {libelle}
            </span>
          ))}
        </p>
      )}
      <details>
        <summary>
          Contrôles un par un ({c.nb_reussis}/{c.nb_controles} réussis)
        </summary>
        <ul className="controles">
          {c.controles.map((k, i) => (
            // Two checks may share a label: the index keeps the keys unique.
            <li key={`${k.libelle}-${i}`} className={k.reussi ? "ok" : "ko"}>
              <span className="sr-only">
                {k.reussi ? "Réussi : " : "Échoué : "}
              </span>
              {k.libelle}
              {k.detail && <> — {k.detail}</>}
              {k.neutralise && (
                <span className="tag">neutralisé par un relecteur</span>
              )}
            </li>
          ))}
        </ul>
      </details>
    </li>
  );
}
