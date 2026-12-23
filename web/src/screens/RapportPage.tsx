import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import {
  api,
  liasseUrl,
  type BienIdentite,
  type DiagnosticVerse,
  type EvenementJournal,
  type LiasseOrigine,
  type RapportDetail,
} from "../api/client";
import { ActionsRapport } from "../components/ActionsRapport";
import { DetailGenerique } from "../components/DetailGenerique";
import { LienDocument, TexteExtrait } from "../components/Document";
import { HistoriqueValeurs } from "../components/HistoriqueValeurs";
import { LecturesEnDesaccord } from "../components/DeuxLectures";
import { DocumentConfiance, useZoneChoisie } from "../components/PageZones";
import { BandeauPassage, usePassageCite } from "../components/PassageCite";
import { ScoreExplique } from "../components/ScoreExplique";
import {
  STATUT_LABELS,
  TYPE_BIEN_LABELS,
  frDate,
  frJour,
  frNombre,
  pagesLabel,
  statutTone,
  typeLabel,
} from "../labels";
import { IMMOBILIER, useLibelleType } from "../domaine";
import { useMoi } from "../useMoi";

const REFRESH_MS = 5000; // the report may still be moving through the pipeline

/** Everything about one report: property, score explained, committed diagnostics, journal. */
export function RapportPage() {
  // useParams reads the ":id" part of the address /rapports/:id (always a string).
  const id = Number(useParams().id);
  const query = useQuery({
    queryKey: ["rapport", id],
    queryFn: () => api.rapport(id),
    refetchInterval: REFRESH_MS,
    enabled: Number.isInteger(id),
  });

  if (!Number.isInteger(id)) return <p>Numéro de rapport invalide.</p>;
  if (query.isPending) return <p className="hint">Chargement…</p>;
  if (query.isError) {
    return (
      <p role="alert" className="alert">
        {query.error.message}
      </p>
    );
  }
  return <Detail rapport={query.data} />;
}

/** A report split from a bundle: where it comes from, and the whole bundle to open. */
function OrigineLiasse({ rapportId, liasse }: { rapportId: number; liasse: LiasseOrigine }) {
  const pages =
    liasse.page_debut !== null && liasse.page_fin !== null
      ? `, ${pagesLabel(liasse.page_debut, liasse.page_fin)}`
      : "";
  return (
    <p className="facts">
      <span>
        Extrait de la liasse « {liasse.fichier} »{pages}
      </span>
      <a href={liasseUrl(rapportId)} target="_blank" rel="noopener">
        Ouvrir la liasse entière ({liasse.nb_pages} pages)
      </a>
    </p>
  );
}

function Detail({ rapport: r }: { rapport: RapportDetail }) {
  const moi = useMoi();
  const peutReviser = moi.data?.role === "relecteur" || moi.data?.role === "admin";
  const cite = usePassageCite(r.id); // opened from the assistant on a passage (#156)
  // The field and page shown under "Document", also changed by "Deux lectures en désaccord".
  const zone = useZoneChoisie(r.id, r.positions, r.confiances, cite.page, r.lectures);
  const libelleType = useLibelleType();
  // Real estate (or a domain not known yet) keeps its own detail; the other domains get the
  // generic one, read from the type's schema by the server (`champs`, `listes`).
  const generique = r.domaine !== null && r.domaine !== IMMOBILIER;

  return (
    <>
      <p className="crumbs">
        <Link to="/suivi">Suivi</Link> / rapport n° {r.id}
      </p>
      <div data-aide="rapport-resume">
        <div className="fiche-tete">
          <h1>{r.fichier}</h1>
          <span className={`badge tone-${statutTone(r.statut)}`}>{STATUT_LABELS[r.statut]}</span>
        </div>
        <div className="facts">
          <span>{libelleType(r.type)}</span>
          <span>Score {r.score ?? "—"}/100</span>
          {r.ocr && <span className="tag">texte obtenu par OCR</span>}
          <span>
            Déposé par {r.depose_par ?? "—"} le {frDate(r.depose_le)}
          </span>
          <LienDocument rapportId={r.id} format={r.format} />
        </div>
      </div>
      {r.liasse && <OrigineLiasse rapportId={r.id} liasse={r.liasse} />}
      {r.message && (
        <p role="alert" className="alert">
          {r.message}
        </p>
      )}
      {r.statut === "REVIEW_REQUIRED" && (
        <AttenteRelecture rapport={r} peutReviser={peutReviser} />
      )}
      <ActionsRapport rapport={r} />

      {r.lectures.length > 0 && (
        <section className="panel" data-aide="rapport-lectures">
          <h2>Deux lectures en désaccord</h2>
          <p className="hint">
            Deux lectures indépendantes du document ont donné des valeurs différentes. DiagBase ne
            choisit pas : un relecteur tranche dans la revue.
          </p>
          <LecturesEnDesaccord
            lectures={r.lectures}
            onVoir={r.nb_pages === null ? undefined : zone.voirLecture}
          />
        </section>
      )}

      {generique ? (
        <section className="panel" data-aide="rapport-champs">
          <h2>Ce qui a été lu dans le document</h2>
          <DetailGenerique champs={r.champs} listes={r.listes} />
          <ExtraitEtAlertes rapport={r} />
        </section>
      ) : (
        <div className="grid-2">
          <section className="panel" data-aide="rapport-bien">
            <h2>Le bien, d'après le document</h2>
            {r.bien ? <Bien bien={r.bien} /> : <p className="hint">Pas encore extrait.</p>}
            <ExtraitEtAlertes rapport={r} />
          </section>

          <section className="panel" data-aide="rapport-diagnostics">
            <h2>Diagnostics versés</h2>
            {r.diagnostics.length === 0 ? (
              <p className="hint">Rien n'est encore versé pour ce rapport.</p>
            ) : (
              r.diagnostics.map((d) => <Diagnostic key={d.id} diagnostic={d} />)
            )}
          </section>
        </div>
      )}

      {r.nb_pages !== null && (
        <section className="panel" data-aide="rapport-document">
          <h2>Document</h2>
          <BandeauPassage cite={cite} />
          <DocumentConfiance
            rapportId={r.id}
            nbPages={r.nb_pages}
            positions={r.positions}
            confiances={r.confiances}
            zone={zone}
            passage={cite.passage?.zones}
          />
        </section>
      )}

      {r.format === "docx" && (
        <section className="panel" aria-label="Texte du document Word">
          <BandeauPassage cite={cite} />
          <TexteExtrait rapportId={r.id} />
        </section>
      )}

      <section className="panel" data-aide="rapport-score">
        <h2>Score qualité expliqué</h2>
        {/* maj_le changes when the report is re-scored: the explanation is then re-read. */}
        <ScoreExplique rapportId={r.id} version={r.maj_le} />
      </section>

      <section className="panel" data-aide="rapport-journal">
        <h2>Journal</h2>
        <Journal evenements={r.journal} />
      </section>

      <section className="panel" data-aide="rapport-historique">
        <h2>Historique des valeurs</h2>
        {/* maj_le changes with the report: the history is then read again. */}
        <HistoriqueValeurs rapportId={r.id} version={r.maj_le} />
      </section>

      {r.json_extrait && (
        <details className="panel">
          <summary>Données extraites (JSON)</summary>
          <pre>{JSON.stringify(r.json_extrait, null, 2)}</pre>
        </details>
      )}
    </>
  );
}

/** Warning card of a report in review (style of the mock-up): what the review has to settle,
 *  from the report's own counters, and the button that opens it for reviewers. */
function AttenteRelecture({ rapport: r, peutReviser }: { rapport: RapportDetail; peutReviser: boolean }) {
  const bloquantes = r.erreurs_bloquantes.length;
  const details = [
    r.nb_desaccords > 0 && `${r.nb_desaccords} écart(s) avec la référence`,
    bloquantes > 0 && `${bloquantes} erreur(s) bloquante(s)`,
  ].filter(Boolean);
  return (
    <div className="fiche-alerte">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="2" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 3l10 18H2z" />
        <path d="M12 10v5M12 18h.01" />
      </svg>
      <div>
        <p className="fiche-alerte-titre">Ce rapport attend une relecture</p>
        <p className="hint">
          {details.length > 0 ? `${details.join(" · ")}. ` : ""}Rien n'est corrigé sans un
          relecteur.
        </p>
        {peutReviser && (
          <Link className="btn btn-primary" to={`/revue/${r.id}`} data-aide="rapport-relire">
            Relire ce rapport
          </Link>
        )}
      </div>
    </div>
  );
}

/** The excerpt the AI quoted as evidence, and its warnings (every domain). */
function ExtraitEtAlertes({ rapport: r }: { rapport: RapportDetail }) {
  return (
    <>
      {r.extrait_justificatif && (
        <>
          <h3>Extrait justificatif</h3>
          <blockquote className="excerpt">{r.extrait_justificatif}</blockquote>
        </>
      )}
      {r.alertes.length > 0 && (
        <p className="hint">Alertes de l'extraction : {r.alertes.join(" ; ")}</p>
      )}
    </>
  );
}

function Bien({ bien }: { bien: BienIdentite }) {
  const typeBien = bien.type_bien ? (TYPE_BIEN_LABELS[bien.type_bien] ?? bien.type_bien) : "—";
  return (
    <dl className="kv">
      <dt>Adresse</dt>
      <dd>
        {bien.adresse ?? "—"}, {bien.code_postal ?? ""} {bien.ville ?? ""}
      </dd>
      {bien.lot && (
        <>
          <dt>Lot</dt>
          <dd>{bien.lot}</dd>
        </>
      )}
      <dt>Type</dt>
      <dd>{typeBien}</dd>
      <dt>Construit en</dt>
      <dd>{bien.annee_construction ?? "—"}</dd>
      <dt>Surface</dt>
      <dd>{bien.surface === null || bien.surface === undefined ? "—" : `${frNombre(bien.surface)} m²`}</dd>
      <dt>Cadastre</dt>
      <dd>{bien.reference_cadastrale ?? "—"}</dd>
    </dl>
  );
}

function Diagnostic({ diagnostic: d }: { diagnostic: DiagnosticVerse }) {
  let validite = "inconnue";
  if (d.date_validite) validite = `jusqu'au ${frJour(d.date_validite)}`;
  else if (d.validite_illimitee) validite = "illimitée";
  return (
    <dl className="kv">
      <dt>Type</dt>
      <dd>
        {typeLabel(d.type_diagnostic)}
        {d.statut !== "actif" && <span className="tag">{d.statut}</span>}
      </dd>
      <dt>Visite</dt>
      <dd>{frJour(d.date_visite)}</dd>
      <dt>Validité</dt>
      <dd>{validite}</dd>
      {d.classe ? (
        <>
          <dt>Classe</dt>
          <dd>
            <span className={`classe c-${d.classe}`}>{d.classe}</span>{" "}
            {d.valeur !== null && `${frNombre(d.valeur)} ${d.unite ?? ""}`}
          </dd>
        </>
      ) : (
        d.valeur !== null && (
          <>
            <dt>Valeur</dt>
            <dd>
              {frNombre(d.valeur)} {d.unite ?? ""}
            </dd>
          </>
        )
      )}
      {d.resultat_binaire !== null && (
        <>
          <dt>Résultat</dt>
          <dd>{d.resultat_binaire ? "présence" : "absence"}</dd>
        </>
      )}
      {d.nb_points_controle > 0 && (
        <>
          <dt>Points</dt>
          <dd>
            {d.nb_points_controle} contrôlés, {d.nb_anomalies} en anomalie
          </dd>
        </>
      )}
      {d.extrait_justificatif && (
        <>
          <dt>Extrait</dt>
          <dd>
            <q>{d.extrait_justificatif}</q>
          </dd>
        </>
      )}
    </dl>
  );
}

function Journal({ evenements }: { evenements: EvenementJournal[] }) {
  return (
    <ol className="timeline">
      {evenements.map((j, i) => (
        // The journal has no id in the API; its order never changes, so the index is a safe key.
        <li key={i}>
          <time dateTime={j.horodatage}>{frDate(j.horodatage)}</time>{" "}
          <strong>
            {EVENEMENT_LABELS[j.evenement] && `${EVENEMENT_LABELS[j.evenement]} : `}
            {j.etat_apres
              ? `${j.etat_avant ? STATUT_LABELS[j.etat_avant] : "Dépôt"} → ${STATUT_LABELS[j.etat_apres]}`
              : j.evenement}
          </strong>{" "}
          <span className="hint">par {j.acteur}</span>
          {j.detail && <div>{detailLisible(j)}</div>}
        </li>
      ))}
    </ol>
  );
}

/** Events of a person acting on the report, named in the journal title. */
const EVENEMENT_LABELS: Record<string, string> = {
  relance_manuelle: "Relance manuelle",
  reclassement: "Reclassement",
};

/** The restart and reclassify events keep their detail as JSON: written out in French. */
function detailLisible(j: EvenementJournal): string {
  const brut = j.detail ?? "";
  if (!(j.evenement in EVENEMENT_LABELS)) return brut;
  let d: Record<string, unknown>;
  try {
    d = JSON.parse(brut) as Record<string, unknown>;
  } catch {
    return brut; // not JSON (older entries): shown as written
  }
  const texte = (v: unknown) => (typeof v === "string" && v !== "" ? v : null);
  const parties: string[] = [];
  if (j.evenement === "reclassement") {
    parties.push(
      `${typeLabel(texte(d.ancien_type))} → ${typeLabel(texte(d.nouveau_type))}`,
    );
  }
  const motif = texte(d.motif);
  parties.push(motif ? `motif : ${motif}` : "sans motif");
  const erreur = texte(d.erreur_precedente);
  if (erreur) parties.push(`erreur précédente : ${erreur}`);
  return parties.join(" ; ");
}
