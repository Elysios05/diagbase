import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { api } from "../api/client";
import { MOI_KEY, useMoi } from "../useMoi";
import { CompteurRevue } from "./CompteurRevue";

/** Page frame: header with navigation and account, then the current screen (<Outlet />). */
export function Layout() {
  return (
    <>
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
      <main className="page">
        <Outlet />
      </main>
    </>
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
      <span>
        {moi.data.nom} <span className="role">{moi.data.role}</span>
      </span>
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
