// The ARIA "combobox" pattern (field + listbox of options, focus kept in the field) has no
// native HTML tag that fits a multi-line field with custom suggestions: the lint rules that
// prefer native tags are switched off for this file on purpose.
/* oxlint-disable jsx-a11y/prefer-tag-over-role, jsx-a11y/no-noninteractive-element-to-interactive-role */
import { useQuery } from "@tanstack/react-query";
import { useState, type KeyboardEvent } from "react";
import { api, type Suggestion } from "../api/client";
import { useDomaine } from "../domaine";
import { useTemporise } from "../useTemporise";

const DELAI_MS = 150;
const TYPES: Record<Suggestion["type"], string> = {
  valeur: "valeur",
  alias: "alias",
  question: "question",
};

type Props = { valeur: string; onChange: (texte: string) => void };

/**
 * The question field with a drop-down of suggestions (values of the base, validated aliases,
 * example questions). Keyboard: arrows move, Enter chooses, Escape closes.
 * Pattern "combobox" (ARIA): the focus stays in the field, `aria-activedescendant` names
 * the highlighted option for screen readers.
 */
export function ChampQuestion({ valeur, onChange }: Props) {
  const [ouvert, setOuvert] = useState(false);
  const [actif, setActif] = useState(-1);
  const debut = useTemporise(valeur, DELAI_MS);
  const { domaine } = useDomaine();

  const requete = useQuery({
    queryKey: ["suggestions", debut, domaine],
    queryFn: () => api.suggestions(debut, domaine),
    enabled: debut.trim().length >= 2,
    staleTime: 60_000,
  });
  // Nothing is shown while the text is shorter than 2 letters, even from an older answer.
  const suggestions =
    debut.trim().length >= 2 ? (requete.data?.suggestions ?? []) : [];
  const visible = ouvert && suggestions.length > 0 && valeur === debut;

  function choisir(s: Suggestion) {
    onChange(s.remplacement);
    setOuvert(false);
    setActif(-1);
  }

  function touche(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (!visible) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActif((actif + 1) % suggestions.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActif((actif - 1 + suggestions.length) % suggestions.length);
    } else if (e.key === "Enter" && suggestions[actif]) {
      // Enter chooses only if the user moved into the list; otherwise it keeps its usual meaning.
      e.preventDefault();
      choisir(suggestions[actif]);
    } else if (e.key === "Escape") {
      e.preventDefault(); // closes the list only, not the help panel (#129)
      setOuvert(false);
      setActif(-1);
    }
  }

  return (
    <div className="champ-suggestions">
      <textarea
        id="question"
        rows={2}
        required
        role="combobox"
        aria-expanded={visible}
        aria-controls="liste-suggestions"
        aria-autocomplete="list"
        aria-activedescendant={
          visible && actif >= 0 ? `suggestion-${actif}` : undefined
        }
        placeholder="Ce bien a-t-il déjà été diagnostiqué pour l'amiante, avec quel résultat ?"
        value={valeur}
        onChange={(e) => {
          onChange(e.target.value);
          setOuvert(true);
          setActif(-1);
        }}
        onKeyDown={touche}
        onBlur={() => setOuvert(false)}
      />
      {visible && (
        <ul
          id="liste-suggestions"
          role="listbox"
          aria-label="Suggestions"
          className="suggestions"
        >
          {suggestions.map((s, i) => (
            <li
              key={`${s.type}-${s.remplacement}`}
              id={`suggestion-${i}`}
              role="option"
              aria-selected={i === actif}
              className={i === actif ? "actif" : undefined}
              // mouseDown (not click) + preventDefault: the field keeps the focus, so its
              // onBlur does not close the list before the choice is made.
              onMouseDown={(e) => {
                e.preventDefault();
                choisir(s);
              }}
            >
              <span>{s.texte}</span>
              <span className="type">{TYPES[s.type]}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
