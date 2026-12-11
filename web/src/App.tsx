import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { AdminPage } from "./screens/AdminPage";
import { AidePage } from "./screens/AidePage";
import { AssistantPage } from "./screens/AssistantPage";
import { ComptePage } from "./screens/ComptePage";
import { ConnexionPage } from "./screens/ConnexionPage";
import { DepotPage } from "./screens/DepotPage";
import { QuestionsPage } from "./screens/QuestionsPage";
import { RapportPage } from "./screens/RapportPage";
import { RevueFilePage } from "./screens/RevueFilePage";
import { RevuePage } from "./screens/RevuePage";
import { SuiviPage } from "./screens/SuiviPage";
import { TableauPage } from "./screens/TableauPage";

/** The screens, by path. To add one: create it in screens/, add it here, and write its help in
 *  aide/ (a test fails if a screen has no help). */
export const ECRANS: { path: string; element: ReactNode }[] = [
  { path: "connexion", element: <ConnexionPage /> },
  { path: "suivi", element: <SuiviPage /> },
  { path: "tableau-de-bord", element: <TableauPage /> },
  // ":id" is a URL parameter, read in the screen with useParams().
  { path: "rapports/:id", element: <RapportPage /> },
  { path: "questions", element: <QuestionsPage /> },
  { path: "assistant", element: <AssistantPage /> },
  { path: "aide", element: <AidePage /> },
  { path: "depot", element: <DepotPage /> },
  { path: "revue", element: <RevueFilePage /> },
  { path: "revue/:id", element: <RevuePage /> },
  { path: "admin", element: <AdminPage /> },
  { path: "compte", element: <ComptePage /> },
];

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        {/* Home page: the dashboard (decision of 6 Dec, issue #76). */}
        <Route index element={<Navigate to="/tableau-de-bord" replace />} />
        {ECRANS.map((e) => (
          <Route key={e.path} path={e.path} element={e.element} />
        ))}
        <Route path="*" element={<p>Page introuvable.</p>} />
      </Route>
    </Routes>
  );
}
