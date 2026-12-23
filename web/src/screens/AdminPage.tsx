import { Link } from "react-router";
import { AliasAppris } from "../components/admin/AliasAppris";
import { Comptes } from "../components/admin/Comptes";
import { Doublons } from "../components/admin/Doublons";
import { DoublonsDiagnostiqueurs } from "../components/admin/DoublonsDiagnostiqueurs";
import { HistoriqueFusions } from "../components/admin/HistoriqueFusions";
import { Maintenance, Reglages } from "../components/admin/Reglages";
import { ReferencesApprises } from "../components/admin/ReferencesApprises";
import { Standardisation } from "../components/admin/Standardisation";
import { Webhooks } from "../components/admin/Webhooks";
import { IMMOBILIER, useDomaine } from "../domaine";
import { useMoi } from "../useMoi";

/** Administration (SPEC §9): duplicates and merge, standardisation, aliases, accounts,
 *  threshold, webhooks, maintenance. The server checks the administrator role on every call; the role
 *  test below only avoids showing a page of refusals to other people. */
export function AdminPage() {
  const moi = useMoi();
  // Duplicates and merges exist for real estate only (properties, diagnosticians): shown for
  // « Tous » and Immobilier, hidden when another domain is chosen in the header.
  const { domaine } = useDomaine();
  const doublons = domaine === null || domaine === IMMOBILIER;
  if (!moi.data) return null;
  if (moi.data.role !== "admin") {
    return (
      <section className="narrow">
        <h1>Administration</h1>
        <p role="alert" className="alert">
          Cette page est réservée aux administrateurs.
        </p>
        {!moi.data.authentifie && <Link to="/connexion">Se connecter</Link>}
      </section>
    );
  }

  return (
    <>
      <h1>Administration</h1>
      <nav className="toc" aria-label="Sections">
        {doublons && (
          <>
            <a href="#doublons">Doublons</a>
            <a href="#diagnostiqueurs">Diagnostiqueurs</a>
            <a href="#fusions">Fusions</a>
          </>
        )}
        <a href="#standardisation">Standardisation</a>
        <a href="#alias">Alias</a>
        <a href="#references">Références apprises</a>
        <a href="#comptes">Comptes</a>
        <a href="#reglages">Réglages</a>
        <a href="#webhooks">Webhooks</a>
        <a href="#maintenance">Maintenance</a>
      </nav>
      {doublons ? (
        <>
          <Doublons />
          <DoublonsDiagnostiqueurs />
          <HistoriqueFusions />
        </>
      ) : (
        <p className="hint">
          Doublons et fusions : immobilier seulement. Choisissez « Tous » ou « Diagnostics
          immobiliers » dans l'en-tête pour les voir.
        </p>
      )}
      <div className="grid-2">
        <Standardisation />
        <Reglages />
      </div>
      <AliasAppris />
      <ReferencesApprises />
      <Webhooks />
      <div className="grid-2">
        <Comptes />
        <Maintenance />
      </div>
    </>
  );
}
