import { Link } from "react-router";
import { Assistant } from "../assistant/Assistant";

/** The assistant on its own page (issue #156). The conversation stays while the page is open. */
export function AssistantPage() {
  return (
    <>
      <h1>Assistant</h1>
      <p className="hint" data-aide="assistant-intro">
        Posez une question sur les documents, sur l'utilisation de DiagBase ou sur les chiffres de
        la base. L'assistant ne répond qu'à partir d'une source, toujours affichée ; s'il ne trouve
        rien, il le dit. <Link to="/aide">Lire le guide utilisateur</Link>
      </p>
      <section className="panel">
        <Assistant />
      </section>
    </>
  );
}
