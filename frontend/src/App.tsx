import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import { PageSkeleton } from "./components/ui";
import Login from "./pages/Login";

// The shell and the login gate ship in the main bundle; every workspace
// page is its own chunk, so first paint never waits for charts or tables.
const Overview = lazy(() => import("./pages/Overview"));
const Workflow = lazy(() => import("./pages/Workflow"));
const Orders = lazy(() => import("./pages/Orders"));
const CutToPack = lazy(() => import("./pages/CutToPack"));
const FactoryPlan = lazy(() => import("./pages/FactoryPlan"));
const Tna = lazy(() => import("./pages/Tna"));
const TnaWorkspace = lazy(() => import("./pages/TnaWorkspace"));
const Uploads = lazy(() => import("./pages/Uploads"));
const Contacts = lazy(() => import("./pages/Contacts"));
const StaffRoles = lazy(() => import("./pages/StaffRoles"));
const Support = lazy(() => import("./pages/Tickets"));
const StageDashboard = lazy(() => import("./pages/StageDashboard"));
const ModulePage = lazy(() => import("./pages/ModulePage"));
const Portal = lazy(() => import("./pages/Portal"));
const PortalEntry = lazy(() => import("./pages/PortalEntry"));
const ClientView = lazy(() => import("./pages/ClientView"));

function NotFound() {
  return (
    <div className="card px-6 py-16 text-center">
      <p className="kicker">404</p>
      <p className="mt-2 text-sm font-semibold text-slate-600">Page not found</p>
      <p className="mt-1 text-xs text-slate-500">Use the navigation to pick a workspace.</p>
    </div>
  );
}

function Boot() {
  return (
    <div className="grid min-h-dvh place-items-center bg-brand">
      <div className="flex items-center gap-3">
        <span className="h-2 w-2 rounded-full bg-accent" aria-hidden />
        <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-400">
          ATLAS PPC AI · checking session
        </p>
      </div>
    </div>
  );
}

export default function App() {
  const { enabled, loading, session } = useAuth();

  // The buyer portal is public: it renders before (and without) the login gate.
  return (
    <Suspense fallback={<PageSkeleton />}>
      <Routes>
        <Route path="/portal" element={<PortalEntry />} />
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
            <Route path="staff-roles" element={<StaffRoles />} />
            <Route path="client-view" element={<ClientView />} />
            {/* Queries and support tickets now share one desk. */}
            <Route path="support" element={<Support />} />
            <Route path="support/queries" element={<Support />} />
            <Route path="tickets" element={<Navigate to="/support" replace />} />
            <Route path="queries" element={<Navigate to="/support/queries" replace />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        )}
      </Routes>
    </Suspense>
  );
}
