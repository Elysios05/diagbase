import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { api } from "../api/client";
import { MOI_KEY, useMoi } from "../useMoi";
import { VisiteProvider } from "../visite/Visite";
import { CompteurRevue } from "./CompteurRevue";

/** Page frame: header with navigation and account, then the current screen (<Outlet />). */
export function Layout() {
  return (
    <VisiteProvider>
      <header className="topbar">
        <Link to="/" className="brand">
          DiagBase
        </Link>
        <nav aria-label="Navigation principale">
          <NavLink to="/tableau-de-bord">Tableau de bord</NavLink>
          <NavLink to="/questions">Interroger</NavLink>
          <NavLink to="/suivi">Suivi</NavLink>
          <LiensRelecteur />
        </nav>
        <Compte />
      </header>
      <BandeauMotDePasse />
      <main className="page">
        <Outlet />
      </main>
    </VisiteProvider>
  );
}

/** Shown to reviewers (and the administration link to administrators only): a convenience,
 *  the server still checks the role on every call. */
function LiensRelecteur() {
  const moi = useMoi();
  const role = moi.data?.role;
  if (role !== "relecteur" && role !== "admin") return null;
  return (
    <>
      <NavLink to="/depot">Dépôt</NavLink>
      <NavLink to="/revue">Revue</NavLink>
      <CompteurRevue />
      {role === "admin" && <NavLink to="/admin">Administration</NavLink>}
    </>
  );
}

function Compte() {
  const moi = useMoi();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const deconnexion = useMutation({
    mutationFn: api.deconnexion,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: MOI_KEY });
      navigate("/connexion");
    },
  });

  if (!moi.data) return null;
  if (!moi.data.authentifie) {
    return (
      <Link to="/connexion" className="compte">
        Se connecter
      </Link>
    );
  }
  return (
    <div className="compte">
      {/* The name opens "Mon compte" (change one's own password), as in the HTMX header. */}
      <Link to="/compte" className="moi">
        {moi.data.nom} <span className="role">{moi.data.role}</span>
      </Link>
      <button
        type="button"
        className="btn-link"
        onClick={() => deconnexion.mutate()}
      >
        Se déconnecter
      </button>
    </div>
  );
}

/** Reminder shown on every screen (except "Mon compte" itself) while the password set by an
 *  administrator is still provisional (`mdp_a_changer`, sent by the server). */
function BandeauMotDePasse() {
  const moi = useMoi();
  const { pathname } = useLocation();
  if (!moi.data?.mdp_a_changer || pathname === "/compte") return null;
  return (
    <p className="bandeau-signal">
      Votre mot de passe est provisoire.{" "}
      <Link to="/compte">Choisissez-en un nouveau</Link> avant de continuer.
    </p>
  );
}
