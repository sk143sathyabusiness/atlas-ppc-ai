const loaders: Record<string, () => Promise<unknown>> = {
  "/": () => import("../pages/Overview"),
  "/workflow": () => import("../pages/Workflow"),
  "/orders": () => import("../pages/Orders"),
  "/cut-to-pack": () => import("../pages/CutToPack"),
  "/factory-plan": () => import("../pages/FactoryPlan"),
  "/tna": () => import("../pages/Tna"),
  "/tna/workspace": () => import("../pages/TnaWorkspace"),
  "/uploads": () => import("../pages/Uploads"),
  "/contacts": () => import("../pages/Contacts"),
  "/staff-roles": () => import("../pages/StaffRoles"),
  "/portal": () => import("../pages/PortalEntry"),
  "/client-view": () => import("../pages/ClientView"),
  "/support": () => import("../pages/Tickets"),
  "/support/queries": () => import("../pages/Tickets"),
  "/sources": () => import("../pages/ModulePage"),
  "/yarn": () => import("../pages/ModulePage"),
  "/yd": () => import("../pages/ModulePage"),
  "/greige": () => import("../pages/ModulePage"),
  "/fdfp": () => import("../pages/ModulePage"),
  "/flow": () => import("../pages/ModulePage"),
};

const warmed = new Set<string>();

/**
 * Warms the route chunk on hover/focus so the click feels instant.
 * Runs at most once per path and never blocks navigation.
 */
export function prefetchPath(path: string) {
  if (warmed.has(path)) return;
  const load = loaders[path];
  if (!load) return;
  warmed.add(path);
  void load().catch(() => {
    warmed.delete(path);
  });
}
