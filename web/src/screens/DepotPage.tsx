import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type DragEvent, useRef, useState } from "react";
import { Link } from "react-router";
import { api, type LimitesDepot, type ResultatDepot } from "../api/client";
import { useDomaines, useLibelleType } from "../domaine";
import { formatTaille, pagesLabel } from "../labels";

/** A file chosen by the user; `cle` is a stable React key (two files may share a name). */
type Choisi = { cle: number; fichier: File };

/** One line of the last sending: waiting, being sent, then the server's answer (or an error).
 *  A file gives one result; a .zip archive gives one result per document inside it. */
type Envoi = Choisi & { resultats?: ResultatDepot[]; erreur?: string };

/** A .zip archive (by its name: the server looks at the content and has the last word). */
function estArchive(fichier: File): boolean {
  return fichier.name.toLowerCase().endsWith(".zip");
}

const ACTIONS: Record<ResultatDepot["action"], { libelle: string; ton: string }> = {
  cree: { libelle: "Déposé", ton: "tone-ok" },
  remplace: { libelle: "Remplacé", ton: "tone-signal" },
  doublon: { libelle: "Déjà connu", ton: "tone-muted" },
  refuse: { libelle: "Refusé", ton: "tone-danger" },
};

/** Deposit screen: choose or drop PDF files, send them, show the server's answer per file. */
export function DepotPage() {
  const limites = useQuery({ queryKey: ["depot", "limites"], queryFn: api.limitesDepot });

  return (
    <>
      <h1>Déposer des rapports</h1>
      {limites.isPending && <p>Chargement…</p>}
      {limites.isError && (
        <p role="alert" className="alert">
          {limites.error.message}
        </p>
      )}
      {limites.data && <Depot limites={limites.data} />}
    </>
  );
}

function Depot({ limites }: { limites: LimitesDepot }) {
  const queryClient = useQueryClient();
  const prochaineCle = useRef(0);
  const [choisis, setChoisis] = useState<Choisi[]>([]);
  const [envois, setEnvois] = useState<Envoi[]>([]);
  const [enCours, setEnCours] = useState(false);
  // null = « Détection automatique » (decision of 11 Dec): the server finds each file's domain.
  const [domaine, setDomaine] = useState<string | null>(null);
  // Only a warning before sending: the server checks the size again and has the last word.
  const tailleMax = (f: File) =>
    (estArchive(f) ? limites.taille_max_archive_mo : limites.taille_max_mo) * 1024 * 1024;
  const tropGros = choisis.filter((c) => c.fichier.size > tailleMax(c.fichier)).length;

  function ajouter(fichiers: FileList | null) {
    if (!fichiers) return;
    const nouveaux = Array.from(fichiers, (fichier) => ({ cle: prochaineCle.current++, fichier }));
    setChoisis((avant) => [...avant, ...nouveaux]);
  }

  function retirer(cle: number) {
    setChoisis((avant) => avant.filter((c) => c.cle !== cle));
  }

  // Files are sent one request at a time: each line gets its answer as soon as it arrives,
  // which is the progress shown on screen (fetch() cannot report bytes sent).
  async function envoyer() {
    const lot: Envoi[] = choisis;
    setChoisis([]);
    setEnvois(lot);
    setEnCours(true);
    for (const ligne of lot) {
      let maj: Partial<Envoi>;
      try {
        const reponse = await api.deposer([ligne.fichier], domaine);
        maj = { resultats: reponse.resultats };
      } catch (error) {
        maj = { erreur: error instanceof Error ? error.message : "Envoi impossible." };
      }
      setEnvois((avant) => avant.map((e) => (e.cle === ligne.cle ? { ...e, ...maj } : e)));
    }
    setEnCours(false);
    // The follow-up screen will show the new reports.
    await queryClient.invalidateQueries({ queryKey: ["rapports"] });
  }

  // The results come first: on a phone they are visible without scrolling past the forms.
  return (
    <>
      {envois.length > 0 && <Resultats envois={envois} />}
      <div className="grid-2">
        <section className="panel" data-aide="depot-envoi">
          <h2>Envoyer des documents</h2>
          <ZoneDepot limites={limites} desactive={enCours} onFichiers={ajouter} />
          <ChoixDomaine valeur={domaine} desactive={enCours} onChange={setDomaine} />
          {choisis.length > 0 && (
            <>
              <ul className="fichiers" aria-label="Fichiers choisis">
                {choisis.map((c) => (
                  <li key={c.cle}>
                    <span className="nom">{c.fichier.name}</span>
                    <span className="muted">{formatTaille(c.fichier.size)}</span>
                    {c.fichier.size > tailleMax(c.fichier) && (
                      <span className="badge tone-signal">
                        Trop volumineux : plus de{" "}
                        {estArchive(c.fichier)
                          ? limites.taille_max_archive_mo
                          : limites.taille_max_mo}{" "}
                        Mo, le serveur le refusera
                      </span>
                    )}
                    <button
                      type="button"
                      className="btn-link"
                      onClick={() => retirer(c.cle)}
                      aria-label={`Retirer ${c.fichier.name}`}
                    >
                      Retirer
                    </button>
                  </li>
                ))}
              </ul>
              {tropGros > 0 && (
                <p role="alert" className="alert">
                  {tropGros === 1
                    ? "Un fichier dépasse"
                    : `${tropGros} fichiers dépassent`}{" "}
                  la taille maximale ({limites.taille_max_mo} Mo par fichier,{" "}
                  {limites.taille_max_archive_mo} Mo par archive) : retirez-le ou réduisez-le
                  avant l'envoi, sinon le serveur le refusera.
                </p>
              )}
              <div className="actions-ligne" data-aide="depot-deposer">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={enCours}
                  onClick={() => void envoyer()}
                >
                  Déposer {choisis.length > 1 ? `les ${choisis.length} fichiers` : "le fichier"}
                </button>
                <button type="button" className="btn-link" onClick={() => setChoisis([])}>
                  Vider la liste
                </button>
              </div>
            </>
          )}
        </section>
        <section className="panel" data-aide="depot-dossier">
          <h2>Dossier surveillé</h2>
          <p>
            Pour un lot important, copiez les documents dans le dossier surveillé ; ils sont déposés au
            passage suivant des workers.
          </p>
          <p>
            <code>{limites.dossier_surveille}</code>
          </p>
          <p className="hint">
            Un fichier déjà traité est signalé « Déjà connu » et n'est pas retraité ; un fichier en revue, rejeté ou en erreur est remplacé
            et relancé ; un fichier en cours de traitement est refusé.
          </p>
        </section>
      </div>
    </>
  );
}

type ChoixProps = {
  valeur: string | null;
  desactive: boolean;
  onChange: (domaine: string | null) => void;
};

/** The domain of the files sent: detected by the server by default, or forced by the user. */
function ChoixDomaine({ valeur, desactive, onChange }: ChoixProps) {
  const domaines = useDomaines();
  return (
    <label className="stack choix-domaine" data-aide="depot-domaine">
      Domaine des documents
      <select
        value={valeur ?? ""}
        disabled={desactive}
        onChange={(e) => onChange(e.target.value || null)}
      >
        <option value="">Détection automatique</option>
        {domaines.data?.domaines.map((d) => (
          <option key={d.code} value={d.code}>
            {d.libelle}
          </option>
        ))}
      </select>
    </label>
  );
}

type ZoneProps = {
  limites: LimitesDepot;
  desactive: boolean;
  onFichiers: (fichiers: FileList | null) => void;
};

/** Drop area with a classic file picker inside (keyboard and touch screens use the picker). */
function ZoneDepot({ limites, desactive, onFichiers }: ZoneProps) {
  const [survol, setSurvol] = useState(false);

  // Without preventDefault() on dragover, the browser would open the dropped PDF itself.
  function onDragOver(event: DragEvent) {
    event.preventDefault();
    setSurvol(true);
  }
  function onDrop(event: DragEvent) {
    event.preventDefault();
    setSurvol(false);
    if (!desactive) onFichiers(event.dataTransfer.files);
  }
  function onChange(event: ChangeEvent<HTMLInputElement>) {
    onFichiers(event.target.files);
    event.target.value = ""; // choosing the same file again fires onChange again
  }

  return (
    <div
      className={survol ? "dropzone survol" : "dropzone"}
      onDragOver={onDragOver}
      onDragLeave={() => setSurvol(false)}
      onDrop={onDrop}
    >
      <p>Glissez ici des documents PDF ou Word (.docx), ou une archive .zip, ou</p>
      <label className="btn">
        Choisir des fichiers
        <input
          type="file"
          className="sr-only"
          multiple
          accept={limites.accept}
          disabled={desactive}
          onChange={onChange}
        />
      </label>
      <p className="hint">
        Formats acceptés : {limites.formats.join(", ")} · {limites.taille_max_mo} Mo au plus par
        fichier. Archive .zip : {limites.taille_max_archive_mo} Mo et {limites.max_documents}{" "}
        documents au plus. Le serveur vérifie chaque fichier et dit pourquoi il en refuse un.
      </p>
    </div>
  );
}

function Resultats({ envois }: { envois: Envoi[] }) {
  const faits = envois.filter((e) => e.resultats || e.erreur).length;
  const termine = faits === envois.length;
  return (
    <section className="panel" aria-label="Résultat du dépôt" data-aide="depot-resultat">
      <h2>Résultat du dépôt</h2>
      <p>
        <progress value={faits} max={envois.length} aria-label="Progression de l'envoi" />{" "}
        <output>
          {termine
            ? `Terminé : ${envois.length} fichier(s) traité(s).`
            : `Envoi en cours : ${faits} sur ${envois.length}…`}
        </output>
      </p>
      <ul className="fichiers resultats">
        {envois.map((e) => (
          <li key={e.cle}>
            <LigneResultat envoi={e} />
          </li>
        ))}
      </ul>
      {termine && (
        <p>
          <Link className="btn" to="/suivi">
            Suivre la file
          </Link>
        </p>
      )}
    </section>
  );
}

function LigneResultat({ envoi }: { envoi: Envoi }) {
  const { resultats, erreur, fichier } = envoi;
  if (erreur) {
    return (
      <>
        <span className="badge tone-danger">Erreur</span>
        <span className="nom">{fichier.name}</span>
        <span>{erreur}</span>
      </>
    );
  }
  if (!resultats) {
    return (
      <>
        <span className="badge tone-muted">En attente</span>
        <span className="nom">{fichier.name}</span>
      </>
    );
  }
  const [seul] = resultats;
  if (resultats.length === 1 && seul && seul.fichier === fichier.name) {
    return <ResultatUnFichier resultat={seul} />;
  }
  // A .zip archive: one line per document found in it (« lot.zip › dossier/a.pdf »).
  return (
    <div className="archive-resultats">
      <p>
        <span className="nom">{fichier.name}</span>{" "}
        <span className="muted">{resultats.length} document(s) dans l'archive</span>
      </p>
      <ul aria-label={`Documents de ${fichier.name}`}>
        {resultats.map((r, i) => (
          <li key={`${i}-${r.fichier}`}>
            <ResultatUnFichier resultat={r} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function ResultatUnFichier({ resultat }: { resultat: ResultatDepot }) {
  const action = ACTIONS[resultat.action];
  return (
    <>
      <span className={`badge ${action.ton}`}>{action.libelle}</span>
      <span>{resultat.message}</span>
      {resultat.liasse_id !== null ? (
        <RapportsDeLaLiasse resultat={resultat} />
      ) : (
        resultat.rapport_id !== null && (
          <Link to={`/rapports/${resultat.rapport_id}`}>
            Voir le rapport n° {resultat.rapport_id}
          </Link>
        )
      )}
    </>
  );
}

/** A bundle (« liasse ») split at deposit: one link per report made from it, in page order. */
function RapportsDeLaLiasse({ resultat }: { resultat: ResultatDepot }) {
  const typeLabel = useLibelleType();
  return (
    <div className="liasse-rapports">
      <p>Rapports créés :</p>
      <ul aria-label={`Rapports issus de ${resultat.fichier}`}>
        {resultat.rapports.map((r) => (
          <li key={r.id}>
            <Link to={`/rapports/${r.id}`}>Rapport n° {r.id}</Link>
            {r.type !== null && <span>{typeLabel(r.type)}</span>}
            {r.page_debut !== null && r.page_fin !== null && (
              <span className="muted">{pagesLabel(r.page_debut, r.page_fin)}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
