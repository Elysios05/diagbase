// Helpers shared by the tests: render a screen with the same providers as main.tsx,
// and a fake fetch() so that no test ever reaches a real server.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App } from "./App";
import { DOMAINES } from "./fixtures";

/** Renders the whole app at `url` (path inside /app/). */
export function renderApp(url: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[url]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** `texte`: a plain-text answer (the user guide) instead of JSON. */
type Route = (
  url: URL,
  init?: RequestInit,
) => { status?: number; body?: unknown; texte?: string };

/** Replaces fetch() by `handler`; returns the mock to inspect the calls. The list of domains
 *  (`/api/domaines`, asked by the header selector on every screen) is answered here. */
export function mockFetch(handler: Route) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    const { status = 200, body, texte } =
      url.pathname === "/api/domaines" ? { body: DOMAINES } : handler(url, init);
    if (texte !== undefined) {
      return new Response(texte, { status, headers: { "Content-Type": "text/plain" } });
    }
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const ANONYME = {
  login: "anonyme",
  nom: "Visiteur",
  role: "lecteur",
  authentifie: false,
  mdp_a_changer: false,
  connexion_requise: false,
};
