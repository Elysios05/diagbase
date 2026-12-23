// Home page blocks of a domain (issue #226): headline, business numbers, « À traiter en
// priorité », the domain's own block and the assistant band. Every figure comes from the API
// (`/api/tableau-de-bord`, the review queue or the follow-up list): nothing is made up here.
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type RapportResume, type TableauDeBord } from "../api/client";
import { domaineDe, IMMOBILIER, useDomaine, useDomaines, useLibelleType } from "../domaine";
import { frEuros, frNombre } from "../labels";
import { useMoi } from "../useMoi";
import { ErreurServeur } from "../components/ErreurServeur";
import { ActiviteDetail, CourbeActivite } from "./Courbe";
import { visuelDe } from "./visuels";

/** How many reports the « À traiter en priorité » table shows. */
const NB_PRIORITES = 5;

function useEstRelecteur(): boolean {
  const role = useMoi().data?.role;
  return role === "relecteur" || role === "admin";
}

/** Headline of the home page, with the domain's background illustration. */
export function Entete({ d }: { d: TableauDeBord | undefined }) {
  const { domaine } = useDomaine();
  const domaines = useDomaines();
  const relecteur = useEstRelecteur();
  const visuel = visuelDe(domaine);
  const libelle = domaineDe(domaines.data?.domaines, domaine)?.libelle ?? "Tous les domaines";

  return (
    <section className="accueil-entete" aria-labelledby="titre-accueil">
      {visuel.illustration}
      <div className="accueil-entete-texte">
        <p className="surtitre">{libelle}</p>
        <h1 id="titre-accueil">{d ? titre(d.file_de_revue, visuel, relecteur) : "Tableau de bord"}</h1>
        <p className="accueil-intro">{visuel.intro}</p>
        <div className="accueil-actions">
          {relecteur && (
            <Link className="btn btn-primary" to="/revue">
              Ouvrir la revue
            </Link>
          )}
          <Link className="btn btn-secondaire" to="/questions">
            Poser une question
          </Link>
          {relecteur && (
            <Link className="btn btn-secondaire" to="/depot">
              {visuel.deposer}
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}

/** « 7 factures attendent votre décision »; a reader cannot decide, so the reports wait for
 *  a review instead. */
function titre(n: number, v: ReturnType<typeof visuelDe>, relecteur: boolean): string {
  if (n === 0) return "Rien n'attend de décision pour l'instant";
  const quoi = relecteur ? "votre décision" : "une relecture";
  return n === 1 ? `1 ${v.document} attend ${quoi}` : `${frNombre(n)} ${v.documents} attendent ${quoi}`;
}

/** The four headline numbers (same wording as before #226, cards of the mock-ups). The
 *  fourth one depends on the domain: what expires soon where documents have a validity, the
 *  rejected ones for invoices (an invoice has no validity). */
export function Indicateurs({ d }: { d: TableauDeBord }) {
  const { domaine } = useDomaine();
  const taux = d.taux_validation_auto;
  const avecValidite = domaine !== null && domaine !== "factures";
  const rejetes = d.volumes.REJECTED ?? 0;
  const somme = (valeurs: number[]) => frNombre(valeurs.reduce((total, n) => total + n, 0));

  return (
    <>
      <div className="kpis" data-aide="tableau-indicateurs">
        <div className="kpi carte apparition">
          <span className="kpi-label">Rapports reçus</span>
          <strong className="kpi-value">{frNombre(d.nb_rapports)}</strong>
          <span className="kpi-ctx">{frNombre(d.en_cours)} en cours de traitement</span>
          <CourbeActivite
            activite={d.activite}
            serie="deposes"
            phrase={(valeurs, periode) => `Déposés ${periode}\u00a0:\u00a0${somme(valeurs)}`}
            vide={d.nb_rapports === 0 ? "Pas encore de données" : "Aucun dépôt en 30 jours"}
          />
        </div>
        <div className="kpi carte apparition">
          <span className="kpi-label">Validés sans intervention</span>
          <div className="kpi-ligne">
            <strong className="kpi-value">
              {taux === null ? "—" : `${Math.round(taux * 100)} %`}
            </strong>
            {taux !== null && <Anneau part={taux} />}
          </div>
          <span className="kpi-ctx">
            {d.valides_auto} sur {d.termines} rapports versés · seuil {d.seuil_qualite}/100
          </span>
          <CourbeActivite
            activite={d.activite}
            serie="verses"
            phrase={(valeurs, periode) => `Versés ${periode}\u00a0:\u00a0${somme(valeurs)}`}
            vide={d.termines === 0 ? "Pas encore de données" : "Aucun versement en 30 jours"}
          />
        </div>
        <Link
          className={`kpi carte apparition kpi-link${d.file_de_revue ? " kpi-signal" : ""}`}
          to="/suivi?statut=REVIEW_REQUIRED"
        >
          <span className="kpi-label">À revoir</span>
          <strong className="kpi-value">{frNombre(d.file_de_revue)}</strong>
          <span className="kpi-ctx">
            {d.plus_ancien_en_revue_jours === null
              ? "file vide"
              : `le plus ancien attend depuis ${d.plus_ancien_en_revue_jours} j`}
          </span>
          <CourbeActivite
            activite={d.activite}
            serie="en_revue"
            phrase={(valeurs, periode) => `Au plus haut ${periode}\u00a0:\u00a0${frNombre(Math.max(...valeurs))}`}
            vide={d.nb_rapports === 0 ? "Pas encore de données" : "Aucune attente en 30 jours"}
          />
        </Link>
        {avecValidite ? (
          <div className="kpi carte apparition">
            <span className="kpi-label">Expirent sous 90 jours</span>
            <strong className="kpi-value">{frNombre(d.expirent_sous_90_jours)}</strong>
            <span className="kpi-ctx">à renouveler bientôt</span>
          </div>
        ) : (
          <Link className="kpi carte apparition kpi-link" to="/suivi?statut=REJECTED">
            <span className="kpi-label">Rejetés</span>
            <strong className="kpi-value">{frNombre(rejetes)}</strong>
            <span className="kpi-ctx">écartés par un relecteur</span>
          </Link>
        )}
      </div>
      <ActiviteDetail activite={d.activite} />
    </>
  );
}

/** A ring that draws itself up to `part` (0 to 1): the share of reports committed without a
 *  person. `pathLength="100"` lets the dash be written in percent. */
function Anneau({ part }: { part: number }) {
  const pourcent = Math.max(0, Math.min(100, part * 100));
  return (
    <svg className="anneau" viewBox="0 0 36 36" aria-hidden="true">
      <circle className="anneau-fond" cx="18" cy="18" r="15" />
      <circle
        className="anneau-part trace"
        cx="18"
        cy="18"
        r="15"
        pathLength="100"
        strokeDasharray={`${pourcent} 100`}
      />
    </svg>
  );
}

/** The first reports of the review queue (reviewers: same order as the « Revue » screen), or
 *  the reports waiting for a review (readers, who cannot open the queue). */
export function Priorites() {
  const { domaine } = useDomaine();
  const relecteur = useEstRelecteur();
  const libelleType = useLibelleType();
  const priorites = useQuery({
    queryKey: ["accueil", "priorites", domaine, relecteur],
    queryFn: async (): Promise<RapportResume[]> =>
      relecteur
        ? (await api.fileRevue(domaine)).rapports
        : (await api.rapports("REVIEW_REQUIRED", domaine)).rapports,
  });
  const rapports = priorites.data?.slice(0, NB_PRIORITES) ?? [];
  const factures = domaine === "factures";

  return (
    <section
      className="carte bloc-priorites apparition"
      aria-labelledby="titre-priorites"
      data-aide="accueil-priorites"
    >
      <div className="bloc-tete">
        <h2 id="titre-priorites">À traiter en priorité</h2>
        <Link to={relecteur ? "/revue" : "/suivi?statut=REVIEW_REQUIRED"}>Tout voir</Link>
      </div>
      <ErreurServeur erreur={priorites.error} />
      {priorites.isPending && <p className="hint bloc-corps">Chargement…</p>}
      {priorites.data && rapports.length === 0 && (
        <p className="hint bloc-corps">Aucun rapport n'attend de relecture.</p>
      )}
      {rapports.length > 0 && (
        <div className="table-scroll-nue">
          <table className="data table-accueil">
            <thead>
              <tr>
                <th scope="col">Document</th>
                {factures && (
                  <th scope="col" className="col-type">
                    Fournisseur lu
                  </th>
                )}
                <th scope="col" className="col-type">
                  Type
                </th>
                {factures && (
                  <th scope="col" className="num col-type">
                    TTC lu
                  </th>
                )}
                <th scope="col" className="num">
                  Score
                </th>
                <th scope="col">À faire</th>
              </tr>
            </thead>
            <tbody>
              {rapports.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link to={relecteur ? `/revue/${r.id}` : `/rapports/${r.id}`} className="fort">
                      {r.fichier}
                    </Link>
                    {/* On a phone the two columns below are hidden: same values, under the name. */}
                    {factures && (
                      <span className="mobile-seul">
                        {r.tiers ?? "Fournisseur non lu"} · {montantLu(r.montant)}
                      </span>
                    )}
                  </td>
                  {factures && <td className="col-type">{r.tiers ?? "Non lu"}</td>}
                  <td className="col-type">{libelleType(r.type)}</td>
                  {factures && <td className="num col-type">{montantLu(r.montant)}</td>}
                  <td className="num">{r.score ?? "—"}</td>
                  <td>
                    <span className={`badge ${r.erreurs_bloquantes.length ? "tone-danger" : "tone-signal"}`}>
                      {aFaire(r)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {factures && rapports.length > 0 && (
        <p className="hint bloc-corps">
          Fournisseur et montant sont lus dans le document : à vérifier pendant la revue.
        </p>
      )}
    </section>
  );
}

/** An amount that was not read is said so: it is not zero. */
function montantLu(montant: number | null): string {
  return montant === null ? "montant non lu" : frEuros(montant);
}

/** What the reviewer has to do, from the report's own counters. */
function aFaire(r: RapportResume): string {
  const bloquantes = r.erreurs_bloquantes.length;
  if (bloquantes > 0) return bloquantes === 1 ? "1 erreur bloquante" : `${bloquantes} erreurs bloquantes`;
  if (r.nb_desaccords > 0) {
    return r.nb_desaccords === 1 ? "1 écart à trancher" : `${r.nb_desaccords} écarts à trancher`;
  }
  return "À relire";
}

/** The block of the domain, next to the priorities: what the review learnt (invoices), or
 *  the documents by type (the others), drawn as bars in the domain's colour. */
export function BlocDomaine({ d }: { d: TableauDeBord }) {
  const { domaine } = useDomaine();
  const libelleType = useLibelleType();
  const types = Object.entries(d.diagnostics_par_type).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...types.map(([, n]) => n));
  const total = types.reduce((somme, [, n]) => somme + n, 0);
  // « Tous » counts the property diagnostics too. Two reports can describe the same diagnostic
  // (same property, type, visit date and firm): it is stored once, so the total can be lower
  // than the number of reports committed.
  const diagnostics = domaine === IMMOBILIER || domaine === null;
  const titreTypes = diagnostics ? "Diagnostics par type" : "Documents par type";
  const surQuoi = diagnostics
    ? `Sur ${frNombre(total)} diagnostic${total > 1 ? "s" : ""} en base ; reçu dans deux rapports, un même diagnostic compte une fois`
    : `Sur les ${frNombre(total)} documents versés`;

  return (
    <section
      className="carte bloc-domaine apparition"
      aria-labelledby="titre-bloc-domaine"
      data-aide="accueil-domaine"
    >
      {domaine === "factures" && (
        <div className="revue-apprend">
          <h2>La revue apprend</h2>
          <p className="hint">Variantes de fournisseurs rapprochées par les relecteurs</p>
          <p className="chiffre-fort">
            {frNombre(d.alias.nombre)}{" "}
            <span>{d.alias.nombre > 1 ? "variantes apprises" : "variante apprise"}</span>
          </p>
          <p className="hint">
            {d.alias.utilisations === 0
              ? "pas encore réutilisées sur d'autres factures"
              : `réutilisées ${frNombre(d.alias.utilisations)} fois sur d'autres factures`}
          </p>
        </div>
      )}
      <h2 id="titre-bloc-domaine">{titreTypes}</h2>
      <p className="hint">
        {total === 0 ? "Rien n'est encore versé." : surQuoi}
      </p>
      {types.length > 0 && (
        <ul className="barres">
          {types.map(([type, n]) => (
            <li key={type}>
              <span className="barres-libelle">{libelleType(type)}</span>
              <span className="barres-piste">
                <span className="barres-valeur pousse" style={{ width: `${(n / max) * 100}%` }} />
              </span>
              <span className="num">{frNombre(n)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Band that leads to the assistant (every role). */
export function BandeauAssistant() {
  return (
    <section className="bandeau-assistant apparition" aria-labelledby="titre-bandeau-assistant">
      <svg className="bandeau-dessin flotte" viewBox="0 0 220 150" aria-hidden="true">
        <rect x="10" y="10" width="120" height="130" rx="10" />
        <path d="M30 40h80M30 60h80M30 80h50" />
        <circle cx="160" cy="80" r="44" />
        <path d="M150 70a12 12 0 1 1 10 18v8M160 106h.01" />
      </svg>
      <div>
        <p className="surtitre">Assistant</p>
        <h2 id="titre-bandeau-assistant">Posez votre question en français</h2>
        <p>
          Les chiffres viennent de la base, les explications des documents eux-mêmes, chaque fait
          cité avec sa page.
        </p>
      </div>
      <Link className="btn btn-inverse" to="/assistant">
        Essayer l'assistant
      </Link>
    </section>
  );
}
