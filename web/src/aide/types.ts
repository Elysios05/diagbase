// Shape of the contextual help of one screen (issue #129). One file per screen in this folder,
// gathered by route in index.ts.

/** A numbered step. `cible` names the element it describes: the element carries the same value
 *  in its `data-aide` attribute (e.g. <section data-aide="suivi-filtres">), and is highlighted
 *  when the step is hovered or reached with the keyboard. */
export type EtapeAide = {
  texte: string;
  cible?: string;
  /** Said instead of the generic sentence when the element is not on the screen. */
  siAbsente?: string;
};

export type QuestionAide = { question: string; reponse: string };

export type AideEcran = {
  titre: string;
  intro: string;
  etapes: EtapeAide[];
  /** "Ce que fait cet écran": what happens without a visible element (refresh, checks…). */
  fonctions: string[];
  /** Only for a screen with a risky action. */
  avertissement?: string;
  /** 3 to 6 questions. */
  faq: QuestionAide[];
};
