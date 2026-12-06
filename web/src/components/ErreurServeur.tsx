/** The server's refusal, word for word ("Le dernier administrateur…", "bien introuvable"…). */
export function ErreurServeur({ erreur }: { erreur: Error | null }) {
  if (!erreur) return null;
  return (
    <p role="alert" className="alert">
      {erreur.message}
    </p>
  );
}
