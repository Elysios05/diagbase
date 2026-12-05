import { Navigate, Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { ConnexionPage } from "./screens/ConnexionPage";
import { SuiviPage } from "./screens/SuiviPage";

/** The list of screens. To add one: create it in screens/ and add a <Route> here. */
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/suivi" replace />} />
        <Route path="connexion" element={<ConnexionPage />} />
        <Route path="suivi" element={<SuiviPage />} />
        <Route path="*" element={<p>Page introuvable.</p>} />
      </Route>
    </Routes>
  );
}
