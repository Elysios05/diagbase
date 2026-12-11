import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type CompteUtilisateur, type Role } from "../../api/client";
import { ROLE_LABELS } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const COMPTES_KEY = ["admin", "utilisateurs"];

/** Accounts and roles. Every rule (last administrator, password length…) is the server's. */
export function Comptes() {
  const queryClient = useQueryClient();
  const comptes = useQuery({
    queryKey: COMPTES_KEY,
    queryFn: api.utilisateurs,
  });
  const [message, setMessage] = useState<string | null>(null);

  async function fait(texte: string) {
    setMessage(texte);
    await queryClient.invalidateQueries({ queryKey: COMPTES_KEY });
  }

  const roles = comptes.data?.roles ?? [];
  const liste = comptes.data?.utilisateurs ?? [];
  return (
    <section className="panel" id="comptes" data-aide="admin-comptes" aria-labelledby="titre-comptes">
      <h2 id="titre-comptes">Comptes et droits</h2>
      {message && <output className="flash-ok">{message}</output>}
      <ErreurServeur erreur={comptes.error} />
      {liste.length > 0 && (
        <div className="table-scroll">
          <table className="compact">
            <thead>
              <tr>
                <th>Compte</th>
                <th>Rôle</th>
                <th>Accès</th>
              </tr>
            </thead>
            <tbody>
              {liste.map((u) => (
                <LigneCompte
                  key={u.login}
                  compte={u}
                  roles={roles}
                  onFait={fait}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <CreerCompte roles={roles} onFait={fait} />
      <Reinitialiser comptes={liste} onFait={fait} />
      <p className="hint">
        Une personne connectée sans rôle attribué a les droits de lecture. Le
        dernier administrateur actif ne peut être ni rétrogradé ni désactivé. Un mot de passe créé ou réinitialisé
        ici est à changer à la première connexion.
      </p>
    </section>
  );
}

type LigneProps = {
  compte: CompteUtilisateur;
  roles: Role[];
  onFait: (message: string) => Promise<void>;
};

function LigneCompte({ compte: u, roles, onFait }: LigneProps) {
  const [role, setRole] = useState<Role>(u.role);
  const changerRole = useMutation({
    mutationFn: () => api.changerRole(u.login, role),
    onSuccess: () =>
      onFait(`${u.login} a maintenant le rôle ${ROLE_LABELS[role]}.`),
  });
  const changerActif = useMutation({
    mutationFn: () => api.changerActif(u.login, !u.actif),
    onSuccess: () =>
      onFait(`Compte ${u.login} ${u.actif ? "désactivé" : "réactivé"}.`),
  });

  function onRole(event: FormEvent) {
    event.preventDefault();
    changerRole.mutate();
  }

  function onActif() {
    const question = `Désactiver le compte ${u.login} ? Il ne pourra plus se connecter.`;
    if (!u.actif || window.confirm(question)) changerActif.mutate();
  }

  return (
    <tr className={u.actif ? undefined : "locked"}>
      <td>
        {u.nom}{" "}
        <small className="muted">
          {u.login}
          {!u.actif && " · désactivé"}
          {u.mdp_a_changer && " · mot de passe provisoire"}
        </small>
      </td>
      <td>
        <form className="inline" onSubmit={onRole}>
          <select
            aria-label={`Rôle de ${u.login}`}
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {roles.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </select>
          <button
            className="btn btn-small"
            type="submit"
            disabled={role === u.role || changerRole.isPending}
          >
            Changer
          </button>
        </form>
        <ErreurServeur erreur={changerRole.error} />
      </td>
      <td>
        <button
          type="button"
          className="btn btn-small"
          disabled={changerActif.isPending}
          onClick={onActif}
        >
          {u.actif ? "Désactiver" : "Réactiver"}
        </button>
        <ErreurServeur erreur={changerActif.error} />
      </td>
    </tr>
  );
}

function CreerCompte({
  roles,
  onFait,
}: {
  roles: Role[];
  onFait: (m: string) => Promise<void>;
}) {
  const [login, setLogin] = useState("");
  const [nom, setNom] = useState("");
  const [role, setRole] = useState<Role>("lecteur");
  const [motDePasse, setMotDePasse] = useState("");
  const creer = useMutation({
    mutationFn: () => api.creerCompte(login, nom, role, motDePasse),
    onSuccess: async (res) => {
      setLogin("");
      setNom("");
      setMotDePasse("");
      await onFait(
        `Compte « ${res.login} » créé ; il devra changer son mot de passe à la première connexion.`,
      );
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    creer.mutate();
  }

  return (
    <details>
      <summary>Créer un compte</summary>
      <form className="stack" onSubmit={onSubmit}>
        <label>
          Identifiant
          <input
            required
            pattern="[a-z0-9][a-z0-9._\-]{1,39}"
            autoComplete="off"
            value={login}
            onChange={(e) => setLogin(e.target.value)}
          />
        </label>
        <label>
          Nom
          <input
            required
            value={nom}
            onChange={(e) => setNom(e.target.value)}
          />
        </label>
        <label>
          Rôle
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {roles.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Mot de passe provisoire
          <input
            type="password"
            required
            minLength={10}
            autoComplete="new-password"
            value={motDePasse}
            onChange={(e) => setMotDePasse(e.target.value)}
          />
        </label>
        <ErreurServeur erreur={creer.error} />
        <div>
          <button className="btn" type="submit" disabled={creer.isPending}>
            Créer le compte
          </button>
        </div>
      </form>
    </details>
  );
}

type ReinitialiserProps = {
  comptes: CompteUtilisateur[];
  onFait: (m: string) => Promise<void>;
};

function Reinitialiser({ comptes, onFait }: ReinitialiserProps) {
  const [login, setLogin] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const loginChoisi = login || comptes[0]?.login || "";
  const reinitialiser = useMutation({
    mutationFn: () => api.reinitialiserMotDePasse(loginChoisi, motDePasse),
    onSuccess: async () => {
      setMotDePasse("");
      await onFait(
        `Mot de passe de ${loginChoisi} réinitialisé ; il devra le changer à la prochaine connexion.`,
      );
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    reinitialiser.mutate();
  }

  return (
    <details>
      <summary>Réinitialiser un mot de passe</summary>
      <form className="stack" onSubmit={onSubmit}>
        <label>
          Compte
          <select
            value={loginChoisi}
            onChange={(e) => setLogin(e.target.value)}
          >
            {comptes.map((u) => (
              <option key={u.login} value={u.login}>
                {u.login}
              </option>
            ))}
          </select>
        </label>
        <label>
          Nouveau mot de passe provisoire
          <input
            type="password"
            required
            minLength={10}
            autoComplete="new-password"
            value={motDePasse}
            onChange={(e) => setMotDePasse(e.target.value)}
          />
        </label>
        <ErreurServeur erreur={reinitialiser.error} />
        <div>
          <button
            className="btn"
            type="submit"
            disabled={reinitialiser.isPending}
          >
            Réinitialiser
          </button>
        </div>
      </form>
    </details>
  );
}
