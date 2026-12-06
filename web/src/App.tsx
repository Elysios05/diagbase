import { Navigate, Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { ConnexionPage } from "./screens/ConnexionPage";
import { DepotPage } from "./screens/DepotPage";
import { RapportPage } from "./screens/RapportPage";
import { RevueFilePage } from "./screens/RevueFilePage";
import { RevuePage } from "./screens/RevuePage";
import { SuiviPage } from "./screens/SuiviPage";

/** The list of screens. To add one: create it in screens/ and add a <Route> here. */
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/suivi" replace />} />
        <Route path="connexion" element={<ConnexionPage />} />
        <Route path="suivi" element={<SuiviPage />} />
        {/* ":id" is a URL parameter, read in the screen with useParams(). */}
        <Route path="rapports/:id" element={<RapportPage />} />
        <Route path="depot" element={<DepotPage />} />
        <Route path="revue" element={<RevueFilePage />} />
        <Route path="revue/:id" element={<RevuePage />} />
        <Route path="*" element={<p>Page introuvable.</p>} />
      </Route>
    </Routes>
  );
}
