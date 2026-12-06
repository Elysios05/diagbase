import { Navigate, Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { AdminPage } from "./screens/AdminPage";
import { ComptePage } from "./screens/ComptePage";
import { ConnexionPage } from "./screens/ConnexionPage";
import { DepotPage } from "./screens/DepotPage";
import { QuestionsPage } from "./screens/QuestionsPage";
import { RapportPage } from "./screens/RapportPage";
import { RevueFilePage } from "./screens/RevueFilePage";
import { RevuePage } from "./screens/RevuePage";
import { SuiviPage } from "./screens/SuiviPage";
import { TableauPage } from "./screens/TableauPage";

/** The list of screens. To add one: create it in screens/ and add a <Route> here. */
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        {/* Home page: the dashboard (decision of 6 Dec, issue #76). */}
        <Route index element={<Navigate to="/tableau-de-bord" replace />} />
        <Route path="connexion" element={<ConnexionPage />} />
        <Route path="suivi" element={<SuiviPage />} />
        <Route path="tableau-de-bord" element={<TableauPage />} />
        {/* ":id" is a URL parameter, read in the screen with useParams(). */}
        <Route path="rapports/:id" element={<RapportPage />} />
        <Route path="questions" element={<QuestionsPage />} />
        <Route path="depot" element={<DepotPage />} />
        <Route path="revue" element={<RevueFilePage />} />
        <Route path="revue/:id" element={<RevuePage />} />
        <Route path="admin" element={<AdminPage />} />
        <Route path="compte" element={<ComptePage />} />
        <Route path="*" element={<p>Page introuvable.</p>} />
      </Route>
    </Routes>
  );
}
