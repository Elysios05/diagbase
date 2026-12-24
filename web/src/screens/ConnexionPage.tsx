import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import { MOI_KEY, useMoi } from "../useMoi";

/** Login form. The server checks the password and sets the session cookie. */
export function ConnexionPage() {
  const [login, setLogin] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const moi = useMoi();

  const connexion = useMutation({
    mutationFn: () => api.connexion(login, motDePasse),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: MOI_KEY });
      navigate("/"); // the home page
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault(); // stay on the page: React sends the request itself
    connexion.mutate();
  }

  return (
    <section className="narrow">
      <h1>Se connecter</h1>
      <p className="lede">
        {moi.data?.connexion_requise
          ? "Un compte est nécessaire pour utiliser DiagBase."
          : "Sans compte, vous pouvez consulter et interroger la base. Déposer et relire des rapports demande un compte relecteur."}
      </p>
      <form className="stack" onSubmit={onSubmit} data-aide="connexion-formulaire">
        <label>
          Identifiant
          <input
            name="login"
            autoComplete="username"
            required
            value={login}
            onChange={(e) => setLogin(e.target.value)}
          />
        </label>
        <label>
          Mot de passe
          <input
            name="mot_de_passe"
            type="password"
            autoComplete="current-password"
            required
            value={motDePasse}
            onChange={(e) => setMotDePasse(e.target.value)}
          />
        </label>
        {connexion.isError && (
          <p role="alert" className="alert">
            {connexion.error.message}
          </p>
        )}
        <button className="btn btn-primary" type="submit" disabled={connexion.isPending}>
          {connexion.isPending ? "Connexion…" : "Se connecter"}
        </button>
      </form>
      <p className="hint">
        Comptes de démonstration : <code>lecteur</code>, <code>relecteur</code>, <code>admin</code>{" "}
        — le mot de passe est identique à l'identifiant.
      </p>
    </section>
  );
}
