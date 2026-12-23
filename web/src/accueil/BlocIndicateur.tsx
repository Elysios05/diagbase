// The domain's own indicator (issue #231): energy classes, amounts by supplier, rents or test
// results. The server chooses the title, the unit and the lines: this block only draws them.
import type { TableauDeBord } from "../api/client";
import { frEuros, frNombre } from "../labels";

type Indicateur = NonNullable<TableauDeBord["indicateur"]>;

function valeurLisible(valeur: number | null, unite: Indicateur["unite"]): string {
  if (valeur === null) return "—";
  return unite === "documents" ? frNombre(valeur) : frEuros(valeur);
}

export function BlocIndicateur({ indicateur }: { indicateur: Indicateur }) {
  const { lignes, unite, nb_documents: nb } = indicateur;
  const montants = unite !== "documents";
  // Energy classes: a coloured letter instead of a label.
  const classes = lignes.every((l) => /^[A-G]$/.test(l.code));
  const max = Math.max(1, ...lignes.map((l) => l.valeur ?? 0));

  return (
    <section className="carte bloc-domaine apparition" aria-labelledby="titre-indicateur">
      <h2 id="titre-indicateur">{indicateur.titre}</h2>
      {nb === 0 ? (
        <p className="hint">Pas encore de données : rien n'est versé.</p>
      ) : (
        <>
          <p className="hint">
            Sur {frNombre(nb)} {nb > 1 ? indicateur.documents : indicateur.document}
          </p>
          {indicateur.chiffre !== null && (
            <p className="chiffre-fort chiffre-indicateur">
              {valeurLisible(indicateur.chiffre, unite)} <span>{indicateur.chiffre_libelle}</span>
            </p>
          )}
          <ul className={`barres ${classes ? "barres-classes" : "barres-empilees"}`}>
            {lignes.map((l) => (
              <li key={l.code}>
                <span className="barres-libelle">
                  {classes ? (
                    <PastilleClasse lettre={l.code} libelle={l.libelle} />
                  ) : (
                    l.libelle
                  )}
                  {montants && (
                    <small>{` · ${frNombre(l.nombre)} document${l.nombre > 1 ? "s" : ""}`}</small>
                  )}
                </span>
                <span className="barres-piste">
                  <span
                    className={`barres-valeur pousse classe-${l.code}`}
                    style={{ width: `${(Math.max(0, l.valeur ?? 0) / max) * 100}%` }}
                  />
                </span>
                <span className="num">{valeurLisible(l.valeur, unite)}</span>
              </li>
            ))}
          </ul>
          {indicateur.lignes_masquees > 0 && (
            <p className="hint note-indicateur">
              {indicateur.lignes_masquees === 1
                ? "et 1 autre, compté dans le total"
                : `et ${frNombre(indicateur.lignes_masquees)} autres, comptés dans le total`}
            </p>
          )}
        </>
      )}
      <NonComptes indicateur={indicateur} />
    </section>
  );
}

/** Letter of an energy class on its regulatory colour. */
function PastilleClasse({ lettre, libelle }: { lettre: string; libelle: string }) {
  return (
    <>
      <span className={`pastille-classe classe-${lettre}`} aria-hidden="true">
        {lettre}
      </span>
      <span className="sr-only">{libelle}</span>
    </>
  );
}

/** What the figures leave out: missing values, and documents nobody has verified yet. */
function NonComptes({ indicateur }: { indicateur: Indicateur }) {
  const { sans_valeur: sansValeur, en_revue: enRevue } = indicateur;
  if (sansValeur === 0 && enRevue === 0) return null;
  return (
    <p className="hint note-indicateur">
      Non comptés :{" "}
      {[
        sansValeur > 0 && `${frNombre(sansValeur)} sans valeur lue`,
        enRevue > 0 && `${frNombre(enRevue)} en revue, pas encore vérifié${enRevue > 1 ? "s" : ""}`,
      ]
        .filter(Boolean)
        .join(" ; ")}
      .
    </p>
  );
}
