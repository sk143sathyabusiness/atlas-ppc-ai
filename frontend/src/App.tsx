import { Route, Routes } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import Contacts from "./pages/Contacts";
import CutToPack from "./pages/CutToPack";
import FactoryPlan from "./pages/FactoryPlan";
import Login from "./pages/Login";
import ModulePage from "./pages/ModulePage";
import Orders from "./pages/Orders";
import Overview from "./pages/Overview";
import Portal from "./pages/Portal";
import Queries from "./pages/Queries";
import StageDashboard from "./pages/StageDashboard";
import Tickets from "./pages/Tickets";
import Tna from "./pages/Tna";
import TnaWorkspace from "./pages/TnaWorkspace";
import Uploads from "./pages/Uploads";
import Workflow from "./pages/Workflow";

function NotFound() {
  return (
    <div className="card px-6 py-16 text-center">
      <p className="text-sm font-semibold text-slate-600">Page not found</p>
      <p className="mt-1 text-xs text-slate-500">Use the navigation to pick a workspace.</p>
    </div>
  );
}

function Boot() {
  return (
    <div className="grid min-h-screen place-items-center bg-brand">
      <p className="font-mono text-xs text-slate-400">ATLAS PPC AI · checking session</p>
    </div>
  );
}

export default function App() {
  const { enabled, loading, session } = useAuth();

  // The buyer portal is public: it renders before (and without) the login gate.
  return (
    <Routes>
      <Route path="/portal/:token" element={<Portal />} />
      {loading ? (
        <Route path="*" element={<Boot />} />
      ) : enabled && !session ? (
        <Route path="*" element={<Login />} />
      ) : (
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          <Route path="workflow" element={<Workflow />} />
          <Route path="orders" element={<Orders />} />
          <Route path="orders/:orderKey" element={<Orders />} />
          <Route path="stages/:source" element={<StageDashboard />} />
          <Route path="cut-to-pack" element={<CutToPack />} />
          <Route path="factory-plan" element={<FactoryPlan />} />
          <Route path="tna" element={<Tna />} />
          <Route path="tna/workspace" element={<TnaWorkspace />} />
          <Route path="sources" element={<ModulePage name="sources" />} />
          <Route path="yarn" element={<ModulePage name="yarn" />} />
          <Route path="yd" element={<ModulePage name="yd" />} />
          <Route path="greige" element={<ModulePage name="greige" />} />
          <Route path="fdfp" element={<ModulePage name="fdfp" />} />
          <Route path="flow" element={<ModulePage name="flow" />} />
          <Route path="uploads" element={<Uploads />} />
          <Route path="contacts" element={<Contacts />} />
          <Route path="queries" element={<Queries />} />
          <Route path="tickets" element={<Tickets />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      )}
    </Routes>
  );
}
