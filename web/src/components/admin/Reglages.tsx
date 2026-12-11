import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, SAUVEGARDE_URL } from "../../api/client";
import { ErreurServeur } from "../ErreurServeur";

const PARAMETRES_KEY = ["admin", "parametres"];

/** Runtime settings, each journaled before → after by the server: automatic validation
 *  threshold, cap on extractions per minute, silent-worker alert delay; then read-only ones. */
export function Reglages() {
  const queryClient = useQueryClient();
  const parametres = useQuery({
    queryKey: PARAMETRES_KEY,
    queryFn: api.parametres,
  });
  const [seuil, setSeuil] = useState<string | null>(null); // null: not edited yet
  const [message, setMessage] = useState<string | null>(null);

  const enregistrer = useMutation({
    mutationFn: (valeur: number) => api.enregistrerSeuil(valeur),
    onSuccess: async (res) => {
      setMessage(
        `Seuil qualité : ${parametres.data?.seuil_qualite} → ${res.seuil_qualite}.`,
      );
      setSeuil(null);
      await queryClient.invalidateQueries({ queryKey: PARAMETRES_KEY });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (seuil !== null) enregistrer.mutate(Number(seuil));
  }

  const p = parametres.data;
  return (
    <section className="panel" id="reglages" data-aide="admin-reglages" aria-labelledby="titre-reglages">
      <h2 id="titre-reglages">Réglages</h2>
      {message && <output className="flash-ok">{message}</output>}
      <ErreurServeur erreur={parametres.error ?? enregistrer.error} />
      {p && (
        <>
          <form className="stack" onSubmit={onSubmit}>
            <label>
              Seuil de validation automatique (40 à 100)
              <input
                type="number"
                min={40}
                max={100}
                required
                value={seuil ?? String(p.seuil_qualite)}
                onChange={(e) => setSeuil(e.target.value)}
              />
            </label>
            <div>
              <button
                className="btn"
                type="submit"
                disabled={seuil === null || enregistrer.isPending}
              >
                Enregistrer le seuil
              </button>
            </div>
          </form>
          <ReglageEntier
            libelle="Extractions lancées par minute au plus (0 = sans plafond)"
            min={0}
            actuel={p.debit_extractions_minute ?? 0}
            bouton="Enregistrer le plafond"
            enregistrer={async (valeur) => {
              const res = await api.enregistrerDebit(valeur);
              return res.debit_extractions_minute === null
                ? "Plafond retiré : les extractions ne sont plus limitées."
                : `Plafond enregistré : ${res.debit_extractions_minute} extraction(s) par minute au plus.`;
            }}
            aide="Limite les appels à l'IA pendant un gros arriéré. La progression du tableau de bord l'affiche."
          />
          <ReglageEntier
            libelle="Alerte « worker silencieux » après (minutes, 1 à 1440)"
            min={1}
            max={1440}
            actuel={p.alerte_worker_delai_minutes}
            bouton="Enregistrer le délai"
            enregistrer={async (valeur) => {
              const res = await api.enregistrerDelaiAlerte(valeur);
              return `Délai d'alerte : ${p.alerte_worker_delai_minutes} → ${res.alerte_worker_delai_minutes} minute(s).`;
            }}
            aide="Un worker sans signe de vie depuis plus longtemps est signalé dans « Santé du système » du tableau de bord."
          />
          <dl className="kv">
            <dt>Fournisseur IA</dt>
            <dd>
              {p.fournisseur_ia}
              {p.fournisseur_ia !== "mock" && ` · ${p.modele_ia}`}
            </dd>
            <dt>Reprises</dt>
            <dd>
              {p.max_retry_structure} pour la structure, {p.max_retry_donnees}{" "}
              pour les données
            </dd>
            <dt>Watchdog</dt>
            <dd>{p.watchdog_s} s</dd>
          </dl>
          <p className="hint">
            Le fournisseur et le modèle se règlent par variables d'environnement
            ; chaque changement de seuil est journalisé (avant → après).
          </p>
        </>
      )}
    </section>
  );
}

type ReglageEntierProps = {
  libelle: string;
  min: number;
  max?: number;
  actuel: number;
  bouton: string;
  /** Saves the value and returns the confirmation sentence. */
  enregistrer: (valeur: number) => Promise<string>;
  aide: string;
};

/** One whole-number setting with its own button. The server checks the bounds and the role. */
function ReglageEntier({
  libelle,
  min,
  max,
  actuel,
  bouton,
  enregistrer,
  aide,
}: ReglageEntierProps) {
  const queryClient = useQueryClient();
  const [valeur, setValeur] = useState<string | null>(null); // null: not edited yet
  const [message, setMessage] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: enregistrer,
    onSuccess: async (texte) => {
      setMessage(texte);
      setValeur(null);
      await queryClient.invalidateQueries({ queryKey: PARAMETRES_KEY });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (valeur !== null) mutation.mutate(Number(valeur));
  }

  return (
    <form className="stack reglage-separe" onSubmit={onSubmit}>
      {message && <output className="flash-ok">{message}</output>}
      <ErreurServeur erreur={mutation.error} />
      <label>
        {libelle}
        <input
          type="number"
          min={min}
          max={max}
          required
          value={valeur ?? String(actuel)}
          onChange={(e) => setValeur(e.target.value)}
        />
      </label>
      <div>
        <button
          className="btn"
          type="submit"
          disabled={valeur === null || mutation.isPending}
        >
          {bouton}
        </button>
      </div>
      <p className="hint">
        {aide} Chaque changement est journalisé (avant → après).
      </p>
    </form>
  );
}

/** Archive the filed reports (their PDF move to the archive folder) and download a backup. */
export function Maintenance() {
  const archiver = useMutation({ mutationFn: api.archiver });

  function onArchiver() {
    const question =
      "Archiver tous les rapports versés ? Leurs fichiers sont déplacés vers le dossier d'archives ; " +
      "les diagnostics restent interrogeables.";
    if (window.confirm(question)) archiver.mutate();
  }

  return (
    <section
      className="panel"
      id="maintenance"
      data-aide="admin-maintenance"
      aria-labelledby="titre-maintenance"
    >
      <h2 id="titre-maintenance">Maintenance</h2>
      {archiver.data && (
        <output className="flash-ok">
          {archiver.data.archives} rapport(s) archivé(s).
        </output>
      )}
      <ErreurServeur erreur={archiver.error} />
      <div className="actions-ligne">
        <button
          type="button"
          className="btn"
          disabled={archiver.isPending}
          onClick={onArchiver}
        >
          Archiver les rapports versés
        </button>
        {/* A plain link: the browser downloads the file itself, with the session cookie. */}
        <a className="btn" href={SAUVEGARDE_URL} download>
          Télécharger une sauvegarde JSON
        </a>
      </div>
      <p className="hint">
        La sauvegarde contient toutes les tables, alias et journal compris. En
        production, utilisez aussi pg_dump.
      </p>
    </section>
  );
}
