import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { BoutonAide, PanneauAide, useRaccourciAide } from "../aide/Aide";
import { api } from "../api/client";
import { DomaineProvider, useDomaine } from "../domaine";
import { BoutonTheme, useTheme } from "../theme";
import { MOI_KEY, useMoi } from "../useMoi";
import { VisiteProvider } from "../visite/Visite";
import { CompteurRevue } from "./CompteurRevue";
import { SelecteurDomaine } from "./SelecteurDomaine";

/** Page frame: header with navigation, domain selector, account and help button, then the
 *  current screen (<Outlet />), and the help panel of that screen (issue #129). */
export function Layout() {
  const { theme, basculer: basculerTheme } = useTheme();
  const [aideOuverte, setAideOuverte] = useState(false);
  const boutonAide = useRef<HTMLButtonElement>(null);

  // useCallback: the same function from one render to the next, so the keyboard listeners
  // (which depend on it) are not removed and added again at every render.
  const fermerAide = useCallback(() => {
    setAideOuverte(false);
    boutonAide.current?.focus(); // the focus goes back to the "?" button
  }, []);
  const basculerAide = useCallback(() => {
    if (aideOuverte) fermerAide();
    else setAideOuverte(true);
  }, [aideOuverte, fermerAide]);
  useRaccourciAide(basculerAide);

  return (
    <DomaineProvider>
      <Theme theme={theme}>
        <VisiteProvider>
          {/* With the panel open, the frame makes room for it so that nothing is hidden. */}
          <div className={aideOuverte ? "cadre aide-ouverte" : "cadre"}>
            <header className="topbar">
              <Link to="/" className="brand">
                DiagBase
              </Link>
              <nav aria-label="Navigation principale" data-aide="navigation">
                <NavLink to="/tableau-de-bord">Tableau de bord</NavLink>
                <NavLink to="/questions">Interroger</NavLink>
                <NavLink to="/assistant">Assistant</NavLink>
                <NavLink to="/suivi">Suivi</NavLink>
                <LiensRelecteur />
              </nav>
              <div className="topbar-droite">
                <SelecteurDomaine />
                <Compte />
                <BoutonTheme theme={theme} onClick={basculerTheme} />
                <BoutonAide ref={boutonAide} ouvert={aideOuverte} onClick={basculerAide} />
              </div>
            </header>
            <main className="page">
              <EcranOuMotDePasse />
            </main>
          </div>
          <PanneauAide ouvert={aideOuverte} onFermer={fermerAide} />
        </VisiteProvider>
      </Theme>
    </DomaineProvider>
  );
}

/** Wraps the whole app: `data-theme` picks the light or dark colours and `data-domaine` the
 *  accent of the chosen domain (CSS variables in styles.css, issue #226). */
function Theme({ theme, children }: { theme: string; children: ReactNode }) {
  const { domaine } = useDomaine();
  return (
    <div className="app" data-theme={theme} data-domaine={domaine ?? "tous"}>
      {children}
    </div>
  );
}

/** Shown to reviewers (and the administration link to administrators only): a convenience,
 *  the server still checks the role on every call. */
function LiensRelecteur() {
  const moi = useMoi();
  const role = moi.data?.role;
  if (role !== "relecteur" && role !== "admin") return null;
  if (moi.data?.mdp_a_changer) return null; // refused by the server until the password is changed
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

/** The current screen, or "Mon compte" while the password set by an administrator is still
 *  provisional (`mdp_a_changer`, sent by the server). The server refuses every other route
 *  anyway (issue #135): this redirect only spares the user a screen full of refusals. */
function EcranOuMotDePasse() {
  const moi = useMoi();
  const { pathname } = useLocation();
  if (moi.data?.connexion_requise && pathname !== "/connexion") {
    return <Navigate to="/connexion" replace />; // anonymous access closed on this server
  }
  if (moi.data?.mdp_a_changer && pathname !== "/compte") {
    return <Navigate to="/compte" replace />;
  }
  return <Outlet />;
}
