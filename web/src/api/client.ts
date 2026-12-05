// Small wrapper around fetch() for the DiagBase JSON API.
// The session is an httpOnly cookie set by POST /api/connexion: the browser sends it
// by itself, so the app never stores a password or a token.
import type { components } from "./schema";

// Types generated from the FastAPI schema (`npm run gen:api`).
type Schemas = components["schemas"];
export type Moi = Schemas["Moi"];
export type Connecte = Schemas["Connecte"];
export type Statut = Schemas["Statut"];
export type RapportResume = Schemas["RapportResume"];
export type ListeRapports = Schemas["ListeRapports"];

/** An API error, with the French message written by the server (`detail`). */
export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let message = `Erreur ${response.status}`;
    try {
      const body: unknown = await response.json();
      if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
        message = body.detail;
      }
    } catch {
      // Body is not JSON: keep the generic message.
    }
    throw new ApiError(response.status, message);
  }
  return (await response.json()) as T;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// One function per endpoint used by the screens.
export const api = {
  moi: () => request<Moi>("/api/moi"),
  connexion: (login: string, motDePasse: string) =>
    postJson<Connecte>("/api/connexion", { login, mot_de_passe: motDePasse }),
  deconnexion: () => postJson<{ statut: string }>("/api/deconnexion", {}),
  rapports: (statut: Statut | null) => {
    const params = new URLSearchParams({ limite: "300" });
    if (statut) params.set("statut", statut);
    return request<ListeRapports>(`/api/rapports?${params}`);
  },
};
