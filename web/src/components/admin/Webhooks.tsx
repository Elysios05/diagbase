import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type EnvoiWebhook, type ListeWebhooks, type WebhookOut } from "../../api/client";
import { useDomaines } from "../../domaine";
import { frDate } from "../../labels";
import { ErreurServeur } from "../ErreurServeur";

const WEBHOOKS_KEY = ["admin", "webhooks"];
const ENVOIS_KEY = ["admin", "webhooks", "envois"];
const REFRESH_MS = 10000; // the worker sends in the background: the log moves by itself

const STATUTS_ENVOI: Record<string, { libelle: string; ton: string }> = {
  en_attente: { libelle: "En attente", ton: "tone-muted" },
  envoye: { libelle: "Envoyé", ton: "tone-ok" },
  echec: { libelle: "Échec", ton: "tone-danger" },
};

/** Signed webhooks (issue #215): another application is told when a report is filed, put
 *  under review or in error. Sending, retries and the address checks are the server's. */
export function Webhooks() {
  const queryClient = useQueryClient();
  const liste = useQuery({ queryKey: WEBHOOKS_KEY, queryFn: api.webhooks });
  const [message, setMessage] = useState<string | null>(null);
  const [secret, setSecret] = useState<string | null>(null); // shown once, after creation

  async function fait(texte: string) {
    setMessage(texte);
    await queryClient.invalidateQueries({ queryKey: WEBHOOKS_KEY });
  }

  const data = liste.data;
  return (
    <section className="panel" id="webhooks" aria-labelledby="titre-webhooks">
      <h2 id="titre-webhooks">Webhooks</h2>
      <p className="hint">
        Prévient une autre application quand un rapport est versé, mis en revue ou en erreur.
        Chaque envoi est signé : en-tête <code>{data?.signature ?? "X-DiagBase-Signature"}</code>{" "}
        = HMAC-SHA256 du corps avec le secret.
      </p>
      {message && <output className="flash-ok">{message}</output>}
      {secret && (
        <p className="flash-ok secret-webhook">
          Secret (affiché une seule fois, copiez-le maintenant) : <code>{secret}</code>
        </p>
      )}
      <ErreurServeur erreur={liste.error} />
      {data && data.webhooks.length > 0 && (
        <TableWebhooks liste={data} onFait={fait} />
      )}
      {data && (
        <CreerWebhook
          liste={data}
          onCree={async (secretCree) => {
            setSecret(secretCree);
            await fait("Webhook ajouté.");
          }}
        />
      )}
      {data && !data.urls_internes_permises && (
        <p className="hint">
          Les adresses internes (localhost, réseau privé) sont refusées, sauf réglage
          DIAGBASE_WEBHOOKS_URL_INTERNES=true sur le serveur.
        </p>
      )}
      <JournalEnvois evenements={data?.evenements ?? []} />
    </section>
  );
}

function TableWebhooks({
  liste,
  onFait,
}: {
  liste: ListeWebhooks;
  onFait: (texte: string) => Promise<void>;
}) {
  const libelles = new Map(liste.evenements.map((e) => [e.code, e.libelle]));
  return (
    <div className="table-scroll">
      <table className="compact">
        <thead>
          <tr>
            <th>Adresse</th>
            <th>Événements</th>
            <th>Domaine</th>
            <th>Envois</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {liste.webhooks.map((w) => (
            <LigneWebhook
              key={w.id}
              webhook={w}
              libelles={libelles}
              onFait={onFait}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LigneWebhook({
  webhook: w,
  libelles,
  onFait,
}: {
  webhook: WebhookOut;
  libelles: Map<string, string>;
  onFait: (texte: string) => Promise<void>;
}) {
  const queryClient = useQueryClient();
  const domaines = useDomaines();
  const libelleDomaine =
    w.domaine === null
      ? "Tous"
      : (domaines.data?.domaines.find((d) => d.code === w.domaine)?.libelle ?? w.domaine);
  const action = useMutation({
    mutationFn: async (quoi: "tester" | "pause" | "supprimer") => {
      if (quoi === "tester") {
        await api.testerWebhook(w.id);
        return "Test mis en file : il part au prochain passage du worker.";
      }
      if (quoi === "pause") {
        await api.activerWebhook(w.id, !w.actif);
        return w.actif ? "Webhook mis en pause." : "Webhook réactivé.";
      }
      await api.supprimerWebhook(w.id);
      return "Webhook supprimé.";
    },
    onSuccess: async (texte) => {
      await onFait(texte);
      await queryClient.invalidateQueries({ queryKey: ENVOIS_KEY });
    },
  });

  function supprimer() {
    if (window.confirm(`Supprimer le webhook vers ${w.url} et son journal d'envois ?`)) {
      action.mutate("supprimer");
    }
  }

  return (
    <tr className={w.actif ? undefined : "muted"}>
      <td className="wrap url">
        {w.url}
        <div className="muted">secret {w.secret_masque}</div>
        {!w.actif && <span className="tag">en pause</span>}
      </td>
      <td>{w.evenements.map((e) => libelles.get(e) ?? e).join(", ")}</td>
      <td>{libelleDomaine}</td>
      <td>
        {w.nb_en_attente} en attente · {w.nb_echecs} échec(s)
      </td>
      <td>
        <div className="actions-ligne">
          <button
            type="button"
            className="btn btn-small"
            disabled={action.isPending}
            onClick={() => action.mutate("tester")}
          >
            Tester
          </button>
          <button
            type="button"
            className="btn btn-small"
            disabled={action.isPending}
            onClick={() => action.mutate("pause")}
          >
            {w.actif ? "Mettre en pause" : "Réactiver"}
          </button>
          <button
            type="button"
            className="btn-link"
            disabled={action.isPending}
            onClick={supprimer}
          >
            Supprimer
          </button>
        </div>
        <ErreurServeur erreur={action.error} />
      </td>
    </tr>
  );
}

function CreerWebhook({
  liste,
  onCree,
}: {
  liste: ListeWebhooks;
  onCree: (secret: string) => Promise<void>;
}) {
  const domaines = useDomaines();
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState("");
  const [domaine, setDomaine] = useState("");
  const [evenements, setEvenements] = useState<string[]>(() =>
    liste.evenements.map((e) => e.code),
  );

  const creer = useMutation({
    mutationFn: () =>
      api.creerWebhook({
        url,
        secret: secret || null,
        evenements,
        domaine: domaine || null,
      }),
    onSuccess: async (cree) => {
      setUrl("");
      setSecret("");
      await onCree(cree.secret);
    },
  });

  function basculer(code: string, coche: boolean) {
    setEvenements((avant) =>
      coche ? [...avant, code] : avant.filter((e) => e !== code),
    );
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    creer.mutate();
  }

  return (
    <form className="stack reglage-separe" onSubmit={onSubmit} aria-label="Ajouter un webhook">
      <h3>Ajouter un webhook</h3>
      <ErreurServeur erreur={creer.error} />
      <label>
        Adresse de réception
        <input
          type="url"
          required
          placeholder="https://…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
      </label>
      <label>
        Secret (facultatif)
        <input
          type="text"
          autoComplete="off"
          minLength={16}
          placeholder="Vide : tiré au hasard"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
        />
      </label>
      <fieldset>
        <legend>Événements</legend>
        {liste.evenements.map((e) => (
          <label key={e.code} className="check">
            <input
              type="checkbox"
              checked={evenements.includes(e.code)}
              onChange={(ev) => basculer(e.code, ev.target.checked)}
            />{" "}
            {e.libelle}
          </label>
        ))}
      </fieldset>
      <label>
        Domaine
        <select value={domaine} onChange={(e) => setDomaine(e.target.value)}>
          <option value="">Tous les domaines</option>
          {domaines.data?.domaines.map((d) => (
            <option key={d.code} value={d.code}>
              {d.libelle}
            </option>
          ))}
        </select>
      </label>
      <div>
        <button
          className="btn"
          type="submit"
          disabled={creer.isPending || evenements.length === 0}
        >
          Ajouter le webhook
        </button>
      </div>
    </form>
  );
}

/** The last 50 deliveries, most recent first, with the server's last answer. */
function JournalEnvois({ evenements }: { evenements: ListeWebhooks["evenements"] }) {
  const libelles = new Map([
    ...evenements.map((e): [string, string] => [e.code, e.libelle]),
    ["test", "Test"],
  ]);
  const envois = useQuery({
    queryKey: ENVOIS_KEY,
    queryFn: api.envoisWebhooks,
    refetchInterval: REFRESH_MS,
  });
  const liste = envois.data?.envois ?? [];
  return (
    <>
      <h3>Journal des envois</h3>
      <ErreurServeur erreur={envois.error} />
      {liste.length === 0 ? (
        <p className="hint">Aucun envoi pour l'instant.</p>
      ) : (
        <div className="table-scroll">
          <table className="compact" aria-label="Journal des envois">
            <thead>
              <tr>
                <th>Date</th>
                <th>Adresse</th>
                <th>Événement</th>
                <th className="num">Rapport</th>
                <th>État</th>
                <th>Dernière réponse</th>
              </tr>
            </thead>
            <tbody>
              {liste.map((e) => (
                <LigneEnvoi key={e.id} envoi={e} libelles={libelles} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function LigneEnvoi({
  envoi: e,
  libelles,
}: {
  envoi: EnvoiWebhook;
  libelles: Map<string, string>;
}) {
  const statut = STATUTS_ENVOI[e.statut] ?? { libelle: e.statut, ton: "tone-muted" };
  return (
    <tr>
      <td>{frDate(e.cree_le)}</td>
      <td className="wrap url">{e.url}</td>
      <td>{libelles.get(e.evenement) ?? e.evenement}</td>
      <td className="num">{e.rapport_id ?? "—"}</td>
      <td>
        <span className={`badge ${statut.ton}`}>{statut.libelle}</span>
        <div className="muted">
          {e.tentatives} tentative(s)
          {e.prochain_essai && ` · prochain essai ${frDate(e.prochain_essai)}`}
        </div>
      </td>
      <td className="wrap">
        {e.dernier_code !== null && `HTTP ${e.dernier_code}`}
        {e.derniere_erreur && <div>{e.derniere_erreur}</div>}
        {e.dernier_code === null && !e.derniere_erreur && "—"}
      </td>
    </tr>
  );
}
