// A passage cited by the assistant (issue #156). Its link opens a report (or the review) as
// /rapports/12?page=3&passage=45: the screen shows page 3 and frames the passage's zones.
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { api, type PassageRapport } from "../api/client";

export type PassageCite = {
  /** Page asked in the address (null: none, or not a number). */
  page: number | null;
  /** The passage, once read from the server (undefined while loading or without one). */
  passage: PassageRapport | undefined;
  /** The server's message when the passage no longer exists (new extraction). */
  erreur: string | null;
};

function entier(valeur: string | null): number | null {
  const n = Number(valeur);
  return valeur !== null && Number.isInteger(n) && n > 0 ? n : null;
}

/** Reads `?page=&passage=` and fetches the passage of report `rapportId`. */
export function usePassageCite(rapportId: number): PassageCite {
  const [params] = useSearchParams();
  const passageId = entier(params.get("passage"));
  const query = useQuery({
    queryKey: ["rapport", rapportId, "passage", passageId],
    queryFn: () => api.passage(rapportId, passageId ?? 0),
    enabled: passageId !== null && Number.isInteger(rapportId),
    staleTime: Infinity, // a passage never changes (a new extraction gives new ids)
  });
  return {
    page: query.data?.page ?? entier(params.get("page")),
    passage: query.data,
    erreur: query.isError ? query.error.message : null,
  };
}

/** Above the document: the cited text (useful for a Word document, which has no page). */
export function BandeauPassage({ cite }: { cite: PassageCite }) {
  if (cite.erreur) {
    return (
      <p role="alert" className="alert">
        {cite.erreur}
        {cite.page !== null && ` La page ${cite.page} est affichée.`}
      </p>
    );
  }
  if (!cite.passage) return null;
  return (
    <div className="passage-cite" data-aide="passage-cite">
      <p>
        <strong>Passage cité par l'assistant</strong>, page {cite.passage.page}
        {cite.passage.zones.length > 0 ? " (encadré sur la page) :" : " :"}
      </p>
      <blockquote className="excerpt">{cite.passage.texte}</blockquote>
    </div>
  );
}
