import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";

const REFRESH_MS = 15000;

/** Header counter for reviewers: how many reports wait in review, how many a colleague has
 *  open. Rendered only for reviewers and administrators (the server checks the role). */
export function CompteurRevue() {
  const attente = useQuery({
    queryKey: ["relecteur", "attente"],
    queryFn: api.attenteRelecteur,
    refetchInterval: REFRESH_MS,
  });
  if (!attente.data) return null;
  const { en_revue, verrouilles } = attente.data;
  const detail =
    verrouilles > 0 ? `, dont ${verrouilles} ouvert(s) par un collègue` : "";
  return (
    <Link
      to="/revue"
      className={en_revue > 0 ? "compteur-revue a-traiter" : "compteur-revue"}
      title={`${en_revue} rapport(s) à relire${detail}`}
      aria-label={`${en_revue} rapport(s) à relire${detail}`}
    >
      <span className="compteur-nombre">{en_revue}</span> à relire
      {verrouilles > 0 && (
        <span className="compteur-verrous"> ({verrouilles} ouvert(s))</span>
      )}
    </Link>
  );
}
