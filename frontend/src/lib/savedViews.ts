/** Saved Views — local-only persistence via localStorage + URL params.

A "view" captures the filter/sort/page state of a table so planners can
bookmark and share specific slices (e.g. "Buyer X overdue", "Yarn stage < 50%").

Storage key: `atlas:saved-views:v1`
URL param: `?view=<view-id>`
*/

export interface SavedView {
  id: string;
  name: string;
  page: "orders" | "stages" | "tna" | "factory-plan";
  params: Record<string, string | number | boolean | undefined>;
  createdAt: string;
  updatedAt: string;
}

const STORAGE_KEY = "atlas:saved-views:v1";

function readAll(): SavedView[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function writeAll(views: SavedView[]): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(STORAGE_KEY, JSON.stringify(views));
}

export function listViews(page?: SavedView["page"]): SavedView[] {
  const views = readAll();
  return page ? views.filter((v) => v.page === page) : views;
}

export function getView(id: string): SavedView | undefined {
  return readAll().find((v) => v.id === id);
}

export function saveView(view: Omit<SavedView, "id" | "createdAt" | "updatedAt">): SavedView {
  const now = new Date().toISOString();
  const newView: SavedView = {
    ...view,
    id: crypto.randomUUID(),
    createdAt: now,
    updatedAt: now,
  };
  const views = readAll();
  views.unshift(newView);
  writeAll(views);
  return newView;
}

export function updateView(id: string, patch: Partial<Omit<SavedView, "id" | "createdAt">>): SavedView | undefined {
  const views = readAll();
  const idx = views.findIndex((v) => v.id === id);
  if (idx === -1) return undefined;
  views[idx] = { ...views[idx], ...patch, updatedAt: new Date().toISOString() };
  writeAll(views);
  return views[idx];
}

export function deleteView(id: string): boolean {
  const views = readAll();
  const filtered = views.filter((v) => v.id !== id);
  if (filtered.length === views.length) return false;
  writeAll(filtered);
  return true;
}

export function applyViewToUrl(view: SavedView): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  url.searchParams.set("view", view.id);
  window.history.replaceState({}, "", url);
}

export function getViewFromUrl(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("view");
}

export function clearViewFromUrl(): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  url.searchParams.delete("view");
  window.history.replaceState({}, "", url);
}

export function paramsToSearchParams(params: SavedView["params"]): URLSearchParams {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      sp.set(key, String(value));
    }
  });
  return sp;
}

export function searchParamsToParams(sp: URLSearchParams): SavedView["params"] {
  const params: SavedView["params"] = {};
  sp.forEach((value, key) => {
    // Try to parse numbers and booleans
    if (value === "true") params[key] = true;
    else if (value === "false") params[key] = false;
    else if (/^\d+$/.test(value)) params[key] = parseInt(value, 10);
    else if (/^\d*\.\d+$/.test(value)) params[key] = parseFloat(value);
    else params[key] = value;
  });
  return params;
}
