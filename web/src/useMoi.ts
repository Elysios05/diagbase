import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";

// Key of the "who am I" query: invalidate it after login / logout to refresh the header.
export const MOI_KEY = ["moi"] as const;

/** Current user as the server sees it (an anonymous visitor is a "lecteur"). */
export function useMoi() {
  return useQuery({ queryKey: MOI_KEY, queryFn: api.moi });
}
