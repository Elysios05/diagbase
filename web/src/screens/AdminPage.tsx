import { Link } from "react-router";
import { AliasAppris } from "../components/admin/AliasAppris";
import { Comptes } from "../components/admin/Comptes";
import { Doublons } from "../components/admin/Doublons";
import { DoublonsDiagnostiqueurs } from "../components/admin/DoublonsDiagnostiqueurs";
import { HistoriqueFusions } from "../components/admin/HistoriqueFusions";
import { Maintenance, Reglages } from "../components/admin/Reglages";
import { Standardisation } from "../components/admin/Standardisation";
import { useMoi } from "../useMoi";

/** Administration (SPEC §9): duplicates and merge, standardisation, aliases, accounts,
 *  threshold, maintenance. The server checks the administrator role on every call; the role
 *  test below only avoids showing a page of refusals to other people. */
export function AdminPage() {
  const moi = useMoi();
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
        <a href="#doublons">Doublons</a>
        <a href="#diagnostiqueurs">Diagnostiqueurs</a>
        <a href="#fusions">Fusions</a>
        <a href="#standardisation">Standardisation</a>
        <a href="#alias">Alias</a>
        <a href="#comptes">Comptes</a>
        <a href="#reglages">Réglages</a>
        <a href="#maintenance">Maintenance</a>
      </nav>
      <Doublons />
      <DoublonsDiagnostiqueurs />
      <HistoriqueFusions />
      <div className="grid-2">
        <Standardisation />
        <Reglages />
      </div>
      <AliasAppris />
      <div className="grid-2">
        <Comptes />
        <Maintenance />
      </div>
    </>
  );
}
