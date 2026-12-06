import { useQuery } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import {
  api,
  type ColonneVue,
  type Filtre,
  type Operateur,
  type SchemaRequetes,
} from "../api/client";
import { OPERATEUR_LABELS, SANS_VALEUR, colonneLabel } from "../labels";

const MAX_FILTRES = 6;

/** One line of the filter builder, as typed by the user. */
type Ligne = {
  cle: number;
  colonne: string;
  operateur: Operateur;
  valeur: string;
};

type Props = { occupe: boolean; onFiltrer: (filtres: Filtre[]) => void };

/** Expert mode: filters without AI. The server builds the SQL and applies the same guard. */
export function FiltresExpert({ occupe, onFiltrer }: Props) {
  const schema = useQuery({
    queryKey: ["requetes", "schema"],
    queryFn: api.schemaRequetes,
  });
  if (schema.isError) {
    return (
      <p role="alert" className="alert">
        {schema.error.message}
      </p>
    );
  }
  if (!schema.data) return <p className="hint">Chargement…</p>;
  return (
    <Formulaire schema={schema.data} occupe={occupe} onFiltrer={onFiltrer} />
  );
}

function Formulaire({
  schema,
  occupe,
  onFiltrer,
}: Props & { schema: SchemaRequetes }) {
  const prochaineCle = useRef(1);
  const [lignes, setLignes] = useState<Ligne[]>([
    { cle: 0, colonne: "", operateur: "=", valeur: "" },
  ]);

  function modifier(cle: number, maj: Partial<Ligne>) {
    setLignes((avant) =>
      avant.map((l) => (l.cle === cle ? { ...l, ...maj } : l)),
    );
  }
  function ajouter() {
    const cle = prochaineCle.current++;
    setLignes((avant) => [
      ...avant,
      { cle, colonne: "", operateur: "=", valeur: "" },
    ]);
  }
  function retirer(cle: number) {
    setLignes((avant) => avant.filter((l) => l.cle !== cle));
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    // Lines without a column are ignored; the server checks columns, operators and values.
    const filtres = lignes.filter((l) => l.colonne).map(versFiltre);
    onFiltrer(filtres);
  }

  return (
    <form className="stack" onSubmit={onSubmit}>
      {lignes.map((l, i) => (
        <LigneFiltre
          key={l.cle}
          numero={i + 1}
          ligne={l}
          schema={schema}
          onModifier={(maj) => modifier(l.cle, maj)}
          onRetirer={lignes.length > 1 ? () => retirer(l.cle) : undefined}
        />
      ))}
      <div className="actions-ligne">
        <button type="submit" className="btn" disabled={occupe}>
          Filtrer
        </button>
        {lignes.length < MAX_FILTRES && (
          <button type="button" className="btn-link" onClick={ajouter}>
            Ajouter un filtre
          </button>
        )}
      </div>
      <p className="hint">
        Le SQL est construit côté serveur et passe par le même garde-fou que les
        questions.
      </p>
    </form>
  );
}

/** "parmi" takes a list ("F ; G"); "est vide" takes nothing; the rest takes the text typed. */
function versFiltre(l: Ligne): Filtre {
  if (SANS_VALEUR.includes(l.operateur))
    return { colonne: l.colonne, operateur: l.operateur };
  if (l.operateur === "parmi") {
    const valeurs = l.valeur
      .split(";")
      .map((v) => v.trim())
      .filter((v) => v !== "");
    return { colonne: l.colonne, operateur: "parmi", valeur: valeurs };
  }
  return {
    colonne: l.colonne,
    operateur: l.operateur,
    valeur: l.valeur.trim() || null,
  };
}

type LigneProps = {
  numero: number;
  ligne: Ligne;
  schema: SchemaRequetes;
  onModifier: (maj: Partial<Ligne>) => void;
  onRetirer?: () => void;
};

function LigneFiltre({
  numero,
  ligne,
  schema,
  onModifier,
  onRetirer,
}: LigneProps) {
  const colonne = schema.colonnes.find((c) => c.nom === ligne.colonne);
  const operateurs = schema.operateurs.filter(
    (o): o is Operateur => o in OPERATEUR_LABELS,
  );
  return (
    <div className="filtre-ligne">
      <select
        aria-label={`Colonne ${numero}`}
        value={ligne.colonne}
        onChange={(e) => onModifier({ colonne: e.target.value, valeur: "" })}
      >
        <option value="">—</option>
        {schema.colonnes.map((c) => (
          <option key={c.nom} value={c.nom} title={c.description}>
            {colonneLabel(c.nom)}
          </option>
        ))}
      </select>
      <select
        aria-label={`Opérateur ${numero}`}
        value={ligne.operateur}
        onChange={(e) => {
          const op = operateurs.find((o) => o === e.target.value);
          if (op) onModifier({ operateur: op });
        }}
      >
        {operateurs.map((o) => (
          <option key={o} value={o}>
            {OPERATEUR_LABELS[o]}
          </option>
        ))}
      </select>
      {!SANS_VALEUR.includes(ligne.operateur) && (
        <ChampValeur
          numero={numero}
          colonne={colonne}
          operateur={ligne.operateur}
          valeur={ligne.valeur}
          valeursConnues={
            colonne ? (schema.dictionnaire.valeurs[colonne.nom] ?? []) : []
          }
          onChange={(valeur) => onModifier({ valeur })}
        />
      )}
      {onRetirer && (
        <button type="button" className="btn-link" onClick={onRetirer}>
          Retirer
        </button>
      )}
      {colonne && (
        <small className="muted filtre-aide">{colonne.description}</small>
      )}
    </div>
  );
}

type ValeurProps = {
  numero: number;
  colonne: ColonneVue | undefined;
  operateur: Operateur;
  valeur: string;
  valeursConnues: string[];
  onChange: (valeur: string) => void;
};

/** The value input fits the column: yes/no, a date, or text with the values found in the base. */
function ChampValeur({
  numero,
  colonne,
  operateur,
  valeur,
  valeursConnues,
  onChange,
}: ValeurProps) {
  const label = `Valeur ${numero}`;
  if (colonne?.type === "booleen") {
    return (
      <select
        aria-label={label}
        value={valeur}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">—</option>
        <option value="oui">oui</option>
        <option value="non">non</option>
      </select>
    );
  }
  if (colonne?.type === "date" && operateur !== "parmi") {
    return (
      <input
        type="date"
        aria-label={label}
        value={valeur}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  // <datalist>: the browser suggests the real values of the column, any text stays allowed.
  const listeId = `valeurs-${numero}`;
  return (
    <>
      <input
        aria-label={label}
        value={valeur}
        list={valeursConnues.length > 0 ? listeId : undefined}
        placeholder={operateur === "parmi" ? "F ; G" : "valeur"}
        onChange={(e) => onChange(e.target.value)}
      />
      {valeursConnues.length > 0 && (
        <datalist id={listeId}>
          {valeursConnues.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </datalist>
      )}
    </>
  );
}
