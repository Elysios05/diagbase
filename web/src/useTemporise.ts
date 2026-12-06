import { useEffect, useState } from "react";

/**
 * Returns `valeur` only after it has stopped changing for `delaiMs` (debounce).
 * Typing "valbrune" fires 8 changes; the API is asked once, when the user pauses.
 */
export function useTemporise<T>(valeur: T, delaiMs: number): T {
  const [temporise, setTemporise] = useState(valeur);
  useEffect(() => {
    const minuteur = setTimeout(() => setTemporise(valeur), delaiMs);
    // Cleanup runs before the next change: the previous timer is cancelled.
    return () => clearTimeout(minuteur);
  }, [valeur, delaiMs]);
  return temporise;
}
