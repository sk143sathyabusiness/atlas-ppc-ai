import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import {
  ROLES,
  ROLE_HINTS,
  ROLE_LABELS,
  useRole,
  type Role,
  type Section,
} from "../auth/RoleContext";
import Assistant from "./Assistant";

type Link = { to: string; label: string; code: string; end?: boolean; staff?: boolean };
type SectionGroup = { id: Section; label: string; links: Link[] };

const SECTIONS: SectionGroup[] = [
  {
    id: "workflow",
    label: "Workflow",
    links: [
      { to: "/workflow", label: "Workflow map", code: "01", end: true },
      { to: "/", label: "Overview", code: "02", end: true },
    ],
  },
  {
    id: "execution",
    label: "Execution",
    links: [{ to: "/orders", label: "Orders", code: "03" }],
  },
  {
    id: "stages",
    label: "Production stages",
    links: [
      { to: "/yarn", label: "Yarn", code: "04" },
      { to: "/yd", label: "YD", code: "05" },
      { to: "/greige", label: "Greige", code: "06" },
      { to: "/fdfp", label: "FDFP", code: "07" },
      { to: "/cut-to-pack", label: "Cut to pack", code: "08", end: true },
      { to: "/factory-plan", label: "Factory plan", code: "09", end: true },
      { to: "/flow", label: "Production flow", code: "10" },
      { to: "/sources", label: "Sources", code: "11" },
    ],
  },
  {
    id: "tna",
    label: "TNA",
    links: [
      { to: "/tna/workspace", label: "TNA workspace", code: "11", staff: true },
      { to: "/tna", label: "TNA inbox", code: "12", end: true, staff: true },
    ],
  },
  {
    id: "data",
    label: "Data & people",
    links: [
      { to: "/uploads", label: "Data in", code: "13", staff: true },
      { to: "/contacts", label: "Contacts", code: "14", staff: true },
      { to: "/queries", label: "Queries", code: "15" },
      { to: "/tickets", label: "Support tickets", code: "16" },
    ],
  },
];

function NavItem({ link, onNavigate }: { link: Link; onNavigate?: () => void }) {
  return (
    <NavLink
      to={link.to}
      end={link.end}
      onClick={onNavigate}
      className={({ isActive }) =>
        `flex items-baseline gap-2.5 border-l-2 px-4 py-2 text-[13px] transition-[background-color,border-color,color] duration-200 ease-micro ${
          isActive
            ? "border-amber-500 bg-white/5 font-semibold text-white"
            : "border-transparent text-slate-400 hover:bg-white/5 hover:text-slate-200"
        }`
      }
    >
      <span className="font-mono text-[10px] text-slate-500">{link.code}</span>
      {link.label}
    </NavLink>
  );
}

function RoleSwitch({ compact = false }: { compact?: boolean }) {
  const { role, setRole } = useRole();
  return (
    <label className={`block ${compact ? "hidden sm:block" : ""}`}>
      <span className="sr-only">Working role</span>
      <select
        value={role}
        onChange={(event) => setRole(event.target.value as Role)}
        className="w-full border border-white/10 bg-brand px-2 py-1 text-[11px] text-slate-200 outline-none focus:border-amber-500"
        title={ROLE_HINTS[role]}
      >
        {ROLES.map((item) => (
          <option key={item} value={item}>
            {ROLE_LABELS[item]}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function Layout() {
  const { enabled, actor, signOut } = useAuth();
  const { role, sections, writable } = useRole();
  const [search, setSearch] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const today = new Date().toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "/" && !(event.target instanceof HTMLInputElement)) {
        event.preventDefault();
        searchRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const groups = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return SECTIONS.filter((section) => sections.includes(section.id))
      .map((section) => ({
        ...section,
        links: section.links.filter(
          (link) =>
            (!link.staff || writable) &&
            (!needle || link.label.toLowerCase().includes(needle)),
        ),
      }))
      .filter((section) => section.links.length > 0);
  }, [search, sections, writable]);

  return (
    <div className="min-h-dvh lg:flex">
      <aside className="hidden w-56 shrink-0 flex-col border-r border-white/5 bg-brand lg:flex">
        <div className="flex items-center gap-2.5 border-b border-white/10 px-4 py-4">
          <img src="/atlas-logo.jpg" alt="ATLAS" className="h-9 w-auto" width={53} height={36} />
          <div>
            <p className="text-[13px] font-semibold leading-tight text-white">ATLAS</p>
            <p className="text-[9px] uppercase tracking-[0.18em] text-amber-500">PPC control</p>
          </div>
        </div>

        <div className="px-3 pt-3">
          <input
            ref={searchRef}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Find a view  /"
            aria-label="Find a view"
            className="w-full border border-white/10 bg-white/5 px-2 py-1.5 text-[11px] text-white placeholder:text-slate-500 outline-none focus:border-amber-500"
          />
        </div>

        <nav className="mt-3 max-h-[calc(100dvh-230px)] overflow-y-auto">
          {groups.map((section) => (
            <div key={section.id} className="mb-2">
              <p className="px-4 pb-1 pt-2 text-[9px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                {section.label}
              </p>
              {section.links.map((link) => (
                <NavItem key={link.to} link={link} />
              ))}
            </div>
          ))}
          {groups.length === 0 ? (
            <p className="px-4 py-3 text-[11px] text-slate-500">No views match “{search}”.</p>
          ) : null}
        </nav>

        <div className="mt-auto border-t border-white/10 px-4 py-3">
          <p className="text-[9px] uppercase tracking-[0.14em] text-slate-500">Working role</p>
          <div className="mt-1">
            <RoleSwitch />
          </div>
          <p className="mt-1 text-[10px] leading-relaxed text-slate-500">
            {ROLE_HINTS[role]}
          </p>
          <p className="mt-2 truncate text-[11px] text-slate-300" title={actor}>
            {enabled ? actor : "Local session"}
          </p>
          {enabled ? (
            <button
              type="button"
              className="mt-1 text-[11px] font-semibold text-amber-500 hover:text-amber-400"
              onClick={() => void signOut()}
            >
              Sign out
            </button>
          ) : null}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-11 items-center justify-between border-b border-line bg-white px-4">
          <div className="flex items-center gap-2.5">
            <img src="/atlas-logo.jpg" alt="ATLAS" className="h-6 w-auto" width={35} height={24} />
            <span className="h-1.5 w-1.5 bg-emerald-600" aria-hidden />
            <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-slate-600">
              {ROLE_LABELS[role]} · production control
            </p>
            <span className="hidden font-mono text-[11px] text-slate-400 sm:inline">{today}</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden max-w-[220px] truncate text-[11px] text-slate-500 md:inline">
              {enabled ? actor : "Local session"}
            </span>
            <div className="w-32">
              <RoleSwitch compact />
            </div>
            {!writable ? (
              <span className="hidden border border-line px-2 py-1 text-[10px] text-slate-500 sm:inline">
                View only
              </span>
            ) : null}
            {enabled ? (
              <button
                type="button"
                className="btn-ghost px-2 py-1 text-[11px]"
                onClick={() => void signOut()}
              >
                Sign out
              </button>
            ) : null}
          </div>
        </header>

        <nav className="flex overflow-x-auto border-b border-line bg-brand lg:hidden">
          {groups.flatMap((section) => section.links).map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.end}
              className={({ isActive }) =>
                `whitespace-nowrap border-b-2 px-3 py-2 text-xs font-medium transition-colors duration-200 ease-micro ${
                  isActive ? "border-amber-500 text-white" : "border-transparent text-slate-400"
                }`
              }
            >
              {link.label}
            </NavLink>
          ))}
        </nav>

        <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-5 sm:px-5">
          <Outlet />
        </main>
      </div>

      <Assistant />
    </div>
  );
}
