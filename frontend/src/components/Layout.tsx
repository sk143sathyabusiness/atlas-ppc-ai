import { NavLink, Outlet } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import Assistant from "./Assistant";

const LINKS = [
  { to: "/", label: "Overview", code: "01", end: true },
  { to: "/orders", label: "Orders", code: "02", end: false },
  { to: "/tna/workspace", label: "TNA workspace", code: "03", end: false },
  { to: "/tna", label: "TNA inbox", code: "04", end: true },
  { to: "/flow", label: "Production flow", code: "05", end: false },
  { to: "/sources", label: "Sources", code: "06", end: false },
  { to: "/yarn", label: "Yarn", code: "07", end: false },
  { to: "/yd", label: "YD", code: "08", end: false },
  { to: "/greige", label: "Greige", code: "09", end: false },
  { to: "/fdfp", label: "FDFP", code: "10", end: false },
  { to: "/uploads", label: "Data in", code: "11", end: false },
  { to: "/contacts", label: "Contacts", code: "12", end: false },
  { to: "/queries", label: "Queries", code: "13", end: false },
];

function NavItem({
  to,
  label,
  code,
  end,
}: {
  to: string;
  label: string;
  code: string;
  end?: boolean;
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        `flex items-baseline gap-2.5 border-l-2 px-4 py-2.5 text-[13px] transition-[background-color,border-color,color] duration-200 ease-micro ${
          isActive
            ? "border-amber-500 bg-white/5 font-semibold text-white"
            : "border-transparent text-slate-400 hover:bg-white/5 hover:text-slate-200"
        }`
      }
    >
      <span className="font-mono text-[10px] text-slate-500">{code}</span>
      {label}
    </NavLink>
  );
}

export default function Layout() {
  const { enabled, actor, signOut } = useAuth();
  const today = new Date().toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  return (
    <div className="min-h-dvh lg:flex">
      <aside className="hidden w-52 shrink-0 flex-col border-r border-white/5 bg-brand lg:flex">
        <div className="flex items-center gap-2.5 border-b border-white/10 px-4 py-4">
          <img
            src="/atlas-logo.jpg"
            alt="ATLAS"
            className="h-9 w-auto"
            width={53}
            height={36}
          />
          <div>
            <p className="text-[13px] font-semibold leading-tight text-white">ATLAS</p>
            <p className="text-[9px] uppercase tracking-[0.18em] text-amber-500">PPC control</p>
          </div>
        </div>

        <nav className="mt-2">
          {LINKS.map((link) => (
            <NavItem key={link.to} {...link} />
          ))}
        </nav>

        <p className="mx-4 mt-6 border-t border-white/10 pt-3 text-[10px] leading-relaxed text-slate-500">
          Stage and cut-to-pack views open from the overview.
        </p>

        <div className="mt-auto border-t border-white/10 px-4 py-3">
          <p className="text-[9px] uppercase tracking-[0.14em] text-slate-500">Signed in</p>
          <p className="mt-1 truncate text-[11px] text-slate-300" title={actor}>
            {enabled ? actor : "Local session"}
          </p>
          {enabled ? (
            <button
              type="button"
              className="mt-2 text-[11px] font-semibold text-amber-500 hover:text-amber-400"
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
              Production control
            </p>
            <span className="hidden font-mono text-[11px] text-slate-400 sm:inline">{today}</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden max-w-[220px] truncate text-[11px] text-slate-500 sm:inline">
              {enabled ? actor : "Local session"}
            </span>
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
          {LINKS.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.end}
              className={({ isActive }) =>
                `whitespace-nowrap border-b-2 px-4 py-2 text-xs font-medium transition-colors duration-200 ease-micro ${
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
