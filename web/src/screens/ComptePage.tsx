import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { ErreurServeur } from "../components/ErreurServeur";
import { MOI_KEY, useMoi } from "../useMoi";
import { dejaVue, marquerVue } from "../visite/memoire";
import { useVisite } from "../visite/Visite";

/** "Mon compte": who I am, and a form to change my own password (every role).
 *  The server checks the current password and the password rules; its refusal is shown as is. */
export function ComptePage() {
  const moi = useMoi();

  if (moi.isPending) return <p className="hint">Chargement…</p>;
  if (moi.isError) return <ErreurServeur erreur={moi.error} />;
  if (!moi.data.authentifie) {
    return (
      <section className="narrow">
        <h1>Mon compte</h1>
        <p>
          <Link to="/connexion">Connectez-vous</Link> pour gérer votre compte.
        </p>
      </section>
    );
  }
  return (
    <section className="narrow">
      <h1>Mon compte</h1>
      <dl className="kv" data-aide="compte-identite">
        <dt>Identifiant</dt>
        <dd>{moi.data.login}</dd>
        <dt>Nom</dt>
        <dd>{moi.data.nom}</dd>
        <dt>Rôle</dt>
        <dd>{moi.data.role}</dd>
      </dl>
      {moi.data.mdp_a_changer && (
        <p className="bandeau-signal">
          Votre mot de passe est provisoire : choisissez-en un nouveau pour accéder à DiagBase.
        </p>
      )}
      <ChangerMotDePasse />
      <VisiteGuidee login={moi.data.login} />
    </section>
  );
}

function ChangerMotDePasse() {
  const [actuel, setActuel] = useState("");
  const [nouveau, setNouveau] = useState("");
  const [confirmation, setConfirmation] = useState("");
  // Checked in the browser only to spare a round trip: the server never sees the confirmation.
  const [ecart, setEcart] = useState(false);
  const queryClient = useQueryClient();

  const changement = useMutation({
    mutationFn: () => api.changerMotDePasse({ actuel, nouveau }),
    onSuccess: async () => {
      setActuel("");
      setNouveau("");
      setConfirmation("");
      // Re-read "who am I": a provisional password is lifted, the other screens open again.
      await queryClient.invalidateQueries({ queryKey: MOI_KEY });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (nouveau !== confirmation) {
      setEcart(true);
      changement.reset(); // hide an earlier success or refusal
      return;
    }
    setEcart(false);
    changement.mutate();
  }

  return (
    <>
      <h2>Changer de mot de passe</h2>
      {changement.isSuccess && <output className="flash-ok">Mot de passe changé.</output>}
      <form className="stack" onSubmit={onSubmit} data-aide="compte-mot-de-passe">
        <label>
          Mot de passe actuel
          <input
            type="password"
            name="actuel"
            autoComplete="current-password"
            required
            value={actuel}
            onChange={(e) => setActuel(e.target.value)}
          />
        </label>
        <label>
          Nouveau mot de passe
          <input
            type="password"
            name="nouveau"
            autoComplete="new-password"
            minLength={10}
            required
            value={nouveau}
            onChange={(e) => setNouveau(e.target.value)}
          />
        </label>
        <label>
          Confirmation
          <input
            type="password"
            name="confirmation"
            autoComplete="new-password"
            minLength={10}
            required
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
        </label>
        <p className="hint">Au moins 10 caractères, en mêlant lettres et chiffres ou symboles.</p>
        {ecart && (
          <p role="alert" className="alert">
            La confirmation ne correspond pas au nouveau mot de passe.
          </p>
        )}
        <ErreurServeur erreur={changement.error} />
        <button className="btn btn-primary" type="submit" disabled={changement.isPending}>
          {changement.isPending ? "Changement…" : "Changer le mot de passe"}
        </button>
      </form>
    </>
  );
}

/** Guided tour: start it again, or choose whether it opens by itself (remembered in this browser). */
function VisiteGuidee({ login }: { login: string }) {
  const { lancer } = useVisite();
  const [auto, setAuto] = useState(() => !dejaVue(login));

  return (
    <section className="stack visite-compte" data-aide="compte-visite">
      <h2>Visite guidée</h2>
      <p className="hint">Une courte présentation des écrans que votre rôle permet d'utiliser.</p>
      <label className="check">
        <input
          type="checkbox"
          checked={auto}
          onChange={(e) => {
            setAuto(e.target.checked);
            marquerVue(login, !e.target.checked);
          }}
        />{" "}
        Ouvrir la visite à la prochaine connexion sur ce navigateur
      </label>
      <p>
        <button type="button" className="btn" onClick={lancer}>
          Lancer la visite
        </button>
      </p>
    </section>
  );
}
