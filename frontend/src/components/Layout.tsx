import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { formatDateTime } from "../lib/format";
import type { TicketRow } from "../lib/types";

import { useAuth } from "../auth/AuthContext";
import {
  ROLES,
  ROLE_HINTS,
  ROLE_LABELS,
  useRole,
  type Role,
  type Section,
} from "../auth/RoleContext";
import { prefetchPath } from "../lib/prefetch";
import {
  useDashboard,
  useResetSidebarOrder,
  useSaveSidebarOrder,
  useSidebarOrder,
  useTickets,
} from "../api/hooks";
import Assistant from "./Assistant";
import CommandPalette from "./CommandPalette";

type Link = { to: string; label: string; code: string; end?: boolean; staff?: boolean };
type SectionGroup = { id: Section; label: string; links: Link[] };

const SECTIONS: SectionGroup[] = [
  {
    id: "workflow",
    label: "Workflow",
    links: [
      { to: "/", label: "Overview", code: "01", end: true },
      { to: "/workflow", label: "Workflow map", code: "02", end: true },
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
      { to: "/tna/workspace", label: "TNA workspace", code: "12", staff: true },
      { to: "/tna", label: "TNA inbox", code: "13", end: true, staff: true },
    ],
  },
  {
    id: "data",
    label: "Data & people",
    links: [
      { to: "/uploads", label: "Data in", code: "14", staff: true },
      { to: "/contacts", label: "Contacts", code: "15", staff: true },
      { to: "/client-view", label: "Client view", code: "17" },
      { to: "/support", label: "Support", code: "16" },
    ],
  },
  {
    // Shown to the admin role only; the role list decides the sections.
    id: "admin",
    label: "Administration",
    links: [{ to: "/staff-roles", label: "Staff & roles", code: "18" }],
  },
];

const SIDEBAR_ORDER_KEY = "atlas-sidebar-order";
const SIDEBAR_GROUP_ORDER_KEY = "atlas-sidebar-group-order";

/** Apply a saved group order (list of section ids). Unknown ids are ignored; new groups keep their place. */
function applyGroupOrder<T extends { id: string }>(items: T[], savedOrder?: string[]): T[] {
  if (!savedOrder?.length) return items;
  const byId = new Map(items.map((item) => [item.id, item]));
  const ordered: T[] = [];
  for (const id of savedOrder) {
    const item = byId.get(id);
    if (item) {
      ordered.push(item);
      byId.delete(id);
    }
  }
  return [...ordered, ...byId.values()];
}

function readSavedList(key: string): string[] {
  try {
    const raw = localStorage.getItem(key);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

/** Apply a saved sidebar order (list of link paths) inside one group. Unknown paths are ignored; new links keep their place. */
function applySavedOrder(links: Link[], savedOrder?: string[]): Link[] {
  let saved = savedOrder;
  if (!saved) {
    try {
      const raw = localStorage.getItem(SIDEBAR_ORDER_KEY);
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      saved = Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === "string") : [];
    } catch {
      saved = [];
    }
  }
  if (!saved.length) return links;
  const byPath = new Map(links.map((link) => [link.to, link]));
  const ordered: Link[] = [];
  for (const path of saved) {
    const link = byPath.get(path);
    if (link) {
      ordered.push(link);
      byPath.delete(path);
    }
  }
  return [...ordered, ...byPath.values()];
}

function NavItem({
  link,
  badge,
  onNavigate,
  reorderable,
  dragArmed,
  isDragging,
  isOver,
  onHandleDown,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
}: {
  link: Link;
  badge?: number;
  onNavigate?: () => void;
  reorderable?: boolean;
  dragArmed?: boolean;
  isDragging?: boolean;
  isOver?: boolean;
  onHandleDown?: () => void;
  onDragStart?: (event: React.DragEvent) => void;
  onDragOver?: (event: React.DragEvent) => void;
  onDrop?: (event: React.DragEvent) => void;
  onDragEnd?: () => void;
}) {
  return (
    <div
      draggable={!!reorderable && !!dragArmed}
      onDragStart={onDragStart}
      onDragOver={onDragOver}
      onDrop={onDrop}
      onDragEnd={onDragEnd}
      className={`rounded-lg ${isDragging ? "opacity-40" : ""} ${
        isOver ? "ring-2 ring-inset ring-accent/80" : ""
      }`}
    >
      <NavLink
        to={link.to}
        end={link.end}
        onClick={onNavigate}
        onMouseEnter={() => prefetchPath(link.to)}
        onFocus={() => prefetchPath(link.to)}
        className={({ isActive }) =>
          `group relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[12.5px] transition-[background-color,color,box-shadow] duration-200 ease-micro ${
            isActive
              ? "bg-accent-grad font-semibold text-white shadow-[0_8px_20px_-12px_rgba(109,74,255,0.95)]"
              : "text-indigo-100/55 hover:bg-white/[0.07] hover:text-white"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span
              aria-hidden
              className={`absolute left-0 top-1/2 h-4 w-[3px] -translate-y-1/2 rounded-full bg-white transition-all duration-200 ease-micro ${
                isActive ? "opacity-100" : "opacity-0 group-hover:opacity-40 bg-indigo-200"
              }`}
            />
            {reorderable ? (
              <span
                role="button"
                tabIndex={-1}
                aria-hidden="true"
                title="Drag to re-order"
                onMouseDown={onHandleDown}
                onClick={(event) => event.preventDefault()}
                className="-ml-1 grid h-5 w-4 shrink-0 cursor-grab place-items-center rounded text-slate-600 transition-colors hover:text-slate-200 active:cursor-grabbing"
              >
                <svg width="8" height="12" viewBox="0 0 8 12" fill="currentColor" aria-hidden>
                  <circle cx="2" cy="2.5" r="1.2" />
                  <circle cx="6" cy="2.5" r="1.2" />
                  <circle cx="2" cy="6" r="1.2" />
                  <circle cx="6" cy="6" r="1.2" />
                  <circle cx="2" cy="9.5" r="1.2" />
                  <circle cx="6" cy="9.5" r="1.2" />
                </svg>
              </span>
            ) : null}
            <span
              className={`w-5 shrink-0 font-mono text-[10px] tabular-nums ${
                isActive ? "text-white/80" : "text-indigo-200/35 group-hover:text-indigo-200/70"
              }`}
            >
              {link.code}
            </span>
            <span className="min-w-0 flex-1 truncate">{link.label}</span>
            {badge ? (
              <span
                aria-label={`${badge} pending`}
                className="ml-auto shrink-0 rounded-full bg-rose-600 px-1.5 py-px font-mono text-[9.5px] font-bold leading-tight text-white"
              >
                {badge > 99 ? "99+" : badge}
              </span>
            ) : null}
          </>
        )}
      </NavLink>
    </div>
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
        className={`w-full rounded-lg border px-2.5 py-1.5 text-[11px] font-medium outline-none transition-colors duration-200 focus:border-accent ${
          compact
            ? "border-line bg-paper text-slate-600"
            : "border-white/10 bg-white/[0.06] text-slate-200"
        }`}
        title={ROLE_HINTS[role]}
      >
        {ROLES.map((item) => (
          <option
            key={item}
            value={item}
            className={compact ? "text-ink" : "bg-brand text-slate-200"}
          >
            {ROLE_LABELS[item]}
          </option>
        ))}
      </select>
    </label>
  );
}

type NotifItem = {
  key: string;
  kind: "tagged" | "reply";
  ticket: TicketRow;
  when: string;
};

const NOTIF_SEEN_PREFIX = "atlas-notif-seen-v1:";

function saveSeenKeys(email: string, keys: string[]) {
  try {
    localStorage.setItem(`${NOTIF_SEEN_PREFIX}${email}`, JSON.stringify(keys.slice(-1000)));
  } catch {
    // Browser storage blocked; seen state then lasts for this session only.
  }
}

/** Up to two letters for the identity badge. */
function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "—";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export default function Layout() {
  const { enabled, actor, signOut } = useAuth();
  const { role, sections, writable, locked, profile, isAdmin } = useRole();
  const location = useLocation();
  const [search, setSearch] = useState("");
  const [sidebarOrder, setSidebarOrder] = useState<string[]>(() => readSavedList(SIDEBAR_ORDER_KEY));
  const [groupOrder, setGroupOrder] = useState<string[]>(() => readSavedList(SIDEBAR_GROUP_ORDER_KEY));
  const sidebarOrderQuery = useSidebarOrder();
  const saveSharedOrder = useSaveSidebarOrder();
  const resetSharedOrder = useResetSidebarOrder();
  const sharedSignatureRef = useRef("");
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [dragGroup, setDragGroup] = useState<string | null>(null);
  const [overGroup, setOverGroup] = useState<string | null>(null);
  const [dragPath, setDragPath] = useState<string | null>(null);
  const [overPath, setOverPath] = useState<string | null>(null);
  const [dragEnabled, setDragEnabled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [seenKeys, setSeenKeys] = useState<string[]>([]);
  const notifRef = useRef<HTMLDivElement>(null);
  const dashboard = useDashboard();
  const tickets = useTickets();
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

  // Shared order (saved in Supabase by an admin) wins over this browser's
  // order. Until the shared table exists, the query returns an empty order
  // and this browser's saved order keeps working.
  const shared = sidebarOrderQuery.data?.shared ? sidebarOrderQuery.data : null;
  useEffect(() => {
    if (!shared || (!shared.links.length && !shared.groups.length)) return;
    const signature = `${shared.updated_at ?? ""}:${shared.updated_by}`;
    if (sharedSignatureRef.current === signature) return;
    sharedSignatureRef.current = signature;
    setSidebarOrder(shared.links);
    setGroupOrder(shared.groups);
    try {
      localStorage.setItem(SIDEBAR_ORDER_KEY, JSON.stringify(shared.links));
      localStorage.setItem(SIDEBAR_GROUP_ORDER_KEY, JSON.stringify(shared.groups));
    } catch {
      // Browser storage blocked; the order still applies for this session.
    }
  }, [shared]);

  const effectiveLinkOrder = shared?.links.length
    ? [...new Set([...shared.links, ...sidebarOrder])]
    : sidebarOrder;
  const effectiveGroupOrder = shared?.groups.length
    ? [...new Set([...shared.groups, ...groupOrder])]
    : groupOrder;

  const groups = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const visible = SECTIONS.filter((section) => sections.includes(section.id))
      .map((section) => ({
        ...section,
        links: section.links.filter(
          (link) =>
            (!link.staff || writable) && (!needle || link.label.toLowerCase().includes(needle)),
        ),
      }))
      .filter((section) => section.links.length > 0)
      .map((section) => ({ ...section, links: applySavedOrder(section.links, effectiveLinkOrder) }));
    return applyGroupOrder(visible, effectiveGroupOrder);
  }, [search, sections, writable, effectiveLinkOrder, effectiveGroupOrder]);

  // Signed in: the account owns name and role, so nothing here is a picker.
  const identity = profile?.full_name?.trim() || actor;
  // Say why a person reads as Viewer, so a bad row is easy to spot.
  const rawRole = (profile?.role ?? "").trim();
  const roleNote = !profile
    ? ""
    : !profile.found
      ? " · not listed"
      : rawRole && !(ROLES as string[]).includes(rawRole)
        ? ` · role "${rawRole}" is not known`
        : "";
  const roleLine = `${ROLE_LABELS[role]}${profile?.department ? ` · ${profile.department}` : ""}${roleNote}`;

  const allLinks = useMemo(() => groups.flatMap((section) => section.links), [groups]);
  const current =
    allLinks.find((link) =>
      link.end ? location.pathname === link.to : location.pathname.startsWith(link.to),
    ) ?? allLinks[0];

  useEffect(() => {
    setSearch("");
    setMobileOpen(false);
  }, [location.pathname]);

  const canReorder = !search.trim();

  // Count badges: late orders, late TNA tasks, open tickets tagged to me.
  const myEmail = (profile?.email || actor || "").toLowerCase();
  const myTickets = tickets.data?.tickets ?? [];
  const taggedOpen = myEmail
    ? myTickets.filter(
        (t) => t.is_open && t.tagged_officials.some((o) => o.email.toLowerCase() === myEmail),
      ).length
    : 0;

  // Notification bell: tickets tagged to me, and updates on tickets I raised.
  // A reply is a status or note change after raising, so updated_at moves
  // while created_at stays fixed. Seen keys live in this browser per email.
  const notifItems: NotifItem[] = useMemo(() => {
    if (!myEmail || !sections.includes("data")) return [];
    const items: NotifItem[] = [];
    for (const t of myTickets) {
      const tagged = t.tagged_officials.some((o) => o.email.toLowerCase() === myEmail);
      if (tagged && t.is_open) {
        items.push({ key: `tagged:${t.ticket_id}`, kind: "tagged", ticket: t, when: t.created_at });
      }
      const mine = (t.created_by || "").toLowerCase() === myEmail;
      if (mine && t.updated_at && t.created_at && t.updated_at > t.created_at) {
        items.push({
          key: `reply:${t.ticket_id}:${t.updated_at}`,
          kind: "reply",
          ticket: t,
          when: t.updated_at,
        });
      }
    }
    items.sort((a, b) => (a.when < b.when ? 1 : -1));
    return items;
  }, [myEmail, myTickets, sections]);

  // Load this user's seen keys; first visit seeds quietly so old tickets
  // do not all show as new. New tickets after that arrive unseen.
  useEffect(() => {
    if (!myEmail || !tickets.data) return;
    const storageKey = `${NOTIF_SEEN_PREFIX}${myEmail}`;
    let stored: string[] | null = null;
    try {
      const raw = localStorage.getItem(storageKey);
      stored = raw ? (JSON.parse(raw) as string[]) : null;
    } catch {
      stored = null;
    }
    if (stored) {
      setSeenKeys(stored);
      return;
    }
    const seed = notifItems.map((item) => item.key);
    saveSeenKeys(myEmail, seed);
    setSeenKeys(seed);
    // notifItems is derived from the same tickets data; seed once per email.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myEmail, tickets.data]);

  const unseenNotifs = notifItems.filter((item) => !seenKeys.includes(item.key));

  function markAllSeen() {
    if (!myEmail) return;
    const next = [...new Set([...seenKeys, ...notifItems.map((item) => item.key)])];
    saveSeenKeys(myEmail, next);
    setSeenKeys(next);
  }

  function markOneSeen(item: NotifItem) {
    if (!myEmail) return;
    const next = [...new Set([...seenKeys, item.key])];
    saveSeenKeys(myEmail, next);
    setSeenKeys(next);
  }

  useEffect(() => {
    if (!notifOpen) return;
    function onDown(event: MouseEvent) {
      if (notifRef.current && !notifRef.current.contains(event.target as Node)) {
        setNotifOpen(false);
      }
    }
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [notifOpen]);

  useEffect(() => {
    setNotifOpen(false);
  }, [location.pathname]);
  function badgeFor(path: string): number | undefined {
    const ov = dashboard.data?.overview;
    if (path === "/orders") return ov?.overdue_orders ? ov.overdue_orders : undefined;
    if (path === "/tna") return ov?.overdue_tasks ? ov.overdue_tasks : undefined;
    if (path === "/tna/workspace") return ov?.overdue_tasks ? ov.overdue_tasks : undefined;
    if (path === "/support") return taggedOpen ? taggedOpen : undefined;
    return undefined;
  }

  function persistOrder(nextLinks: Link[], nextGroupIds: string[]) {
    // Merge with the saved lists so a role that cannot see every group or
    // link never drops the hidden entries from the saved order.
    const links = [...new Set([...nextLinks.map((l) => l.to), ...effectiveLinkOrder])];
    const groupIds = [...new Set([...nextGroupIds, ...effectiveGroupOrder])];
    setSidebarOrder(links);
    setGroupOrder(groupIds);
    try {
      localStorage.setItem(SIDEBAR_ORDER_KEY, JSON.stringify(links));
      localStorage.setItem(SIDEBAR_GROUP_ORDER_KEY, JSON.stringify(groupIds));
    } catch {
      // Browser storage is full or blocked; the order still works for this session.
    }
    if (!isAdmin) return;
    // One shared save for the whole team, sent once after the last drop.
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(() => {
      saveSharedOrder.mutate(
        { groups: groupIds, links },
        { onError: () => undefined },
      );
    }, 600);
  }

  function saveOrder(nextVisible: Link[]) {
    persistOrder(nextVisible, groups.map((g) => g.id));
  }

  function moveGroup(fromId: string, toId: string) {
    const ids: string[] = groups.map((g) => g.id);
    const from = ids.indexOf(fromId);
    const to = ids.indexOf(toId);
    if (from === -1 || to === -1 || from === to) return;
    const [moved] = ids.splice(from, 1);
    ids.splice(to, 0, moved);
    persistOrder(allLinks, ids);
  }

  function resetOrder() {
    if (!window.confirm("Reset the menu order to the default for everyone?")) return;
    setSidebarOrder([]);
    setGroupOrder([]);
    sharedSignatureRef.current = "";
    try {
      localStorage.removeItem(SIDEBAR_ORDER_KEY);
      localStorage.removeItem(SIDEBAR_GROUP_ORDER_KEY);
    } catch {
      // Browser storage blocked; the reset still applies for this session.
    }
    if (isAdmin) resetSharedOrder.mutate(undefined, { onError: () => undefined });
  }

  function moveLink(sectionId: Section, fromPath: string, toPath: string) {
    const section = groups.find((g) => g.id === sectionId);
    if (!section) return;
    const links = section.links.slice();
    const from = links.findIndex((l) => l.to === fromPath);
    const to = links.findIndex((l) => l.to === toPath);
    if (from === -1 || to === -1 || from === to) return;
    const [moved] = links.splice(from, 1);
    links.splice(to, 0, moved);
    saveOrder(links);
  }

  return (
    <div className="min-h-dvh lg:flex">
      <aside className="relative sticky top-0 hidden h-dvh w-[248px] shrink-0 flex-col overflow-hidden border-r border-black/40 bg-brand-grad lg:flex">
        <div
          aria-hidden
          className="pointer-events-none absolute -left-16 top-24 h-56 w-56 rounded-full bg-violet-500/25 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -right-16 bottom-16 h-48 w-48 rounded-full bg-sky-500/20 blur-3xl"
        />
        <div className="relative flex items-center gap-3 border-b border-white/[0.08] px-4 py-4">
          <span className="grid h-10 w-10 place-items-center overflow-hidden rounded-lg bg-gradient-to-br from-violet-500/40 to-sky-500/30 ring-1 ring-inset ring-white/20">
            <img src="/atlas-logo.jpg" alt="ATLAS" className="h-8 w-auto" width={47} height={32} />
          </span>
          <div className="min-w-0">
            <p className="text-[13px] font-semibold leading-tight tracking-tight text-white">
              ATLAS
            </p>
                        <p className="mt-0.5 text-[9px] uppercase tracking-[0.2em] text-violet-300">
              PPC control
            </p>
          </div>
        </div>

        <div className="relative px-3 pt-3.5">
          <div className="relative">
            <input
              ref={searchRef}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Find a view"
              aria-label="Find a view"
              className="w-full rounded-lg border border-white/10 bg-white/[0.06] py-1.5 pl-2.5 pr-8 text-[11.5px] text-white outline-none transition-colors duration-200 placeholder:text-indigo-200/40 focus:border-violet-400/80 focus:bg-white/[0.1]"
            />
            <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 rounded border border-white/10 px-1 font-mono text-[9px] text-slate-500">
              /
            </kbd>
          </div>
        </div>

        <nav className="sidebar-nav relative mt-4 min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 pb-4">
          {groups.map((section) => (
            <div
              key={section.id}
              draggable={canReorder && dragEnabled && dragGroup === null && dragPath === null}
              onDragStart={(event) => {
                setDragGroup(section.id);
                event.dataTransfer.effectAllowed = "move";
                event.dataTransfer.setData("text/plain", section.id);
              }}
              onDragOver={(event) => {
                if (!dragGroup || dragGroup === section.id) return;
                event.preventDefault();
                event.dataTransfer.dropEffect = "move";
                setOverGroup(section.id);
              }}
              onDrop={(event) => {
                if (!dragGroup) return;
                event.preventDefault();
                moveGroup(dragGroup, section.id);
                setDragGroup(null);
                setOverGroup(null);
                setDragEnabled(false);
              }}
              onDragEnd={() => {
                setDragGroup(null);
                setOverGroup(null);
                setDragEnabled(false);
              }}
              className={`mb-3 rounded-lg ${dragGroup === section.id ? "opacity-40" : ""} ${
                overGroup === section.id ? "ring-2 ring-inset ring-accent/80" : ""
              }`}
            >
              <div className="flex items-center gap-1 px-2.5 pb-1.5">
                {canReorder ? (
                  <span
                    role="button"
                    tabIndex={-1}
                    aria-hidden="true"
                    title="Drag to re-order this group"
                    onMouseDown={() => setDragEnabled(true)}
                    onClick={(event) => event.preventDefault()}
                    className="-ml-1 grid h-4 w-3.5 shrink-0 cursor-grab place-items-center rounded text-slate-600 transition-colors hover:text-slate-200 active:cursor-grabbing"
                  >
                    <svg width="7" height="10" viewBox="0 0 8 12" fill="currentColor" aria-hidden>
                      <circle cx="2" cy="2.5" r="1.2" />
                      <circle cx="6" cy="2.5" r="1.2" />
                      <circle cx="2" cy="6" r="1.2" />
                      <circle cx="6" cy="6" r="1.2" />
                      <circle cx="2" cy="9.5" r="1.2" />
                      <circle cx="6" cy="9.5" r="1.2" />
                    </svg>
                  </span>
                ) : null}
                <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-indigo-200/45">
                  {section.label}
                </p>
              </div>
              <div className="space-y-0.5">
                {section.links.map((link) => (
                  <NavItem
                    key={link.to}
                    link={link}
                    badge={badgeFor(link.to)}
                    reorderable={canReorder}
                    dragArmed={dragEnabled && dragPath === null}
                    isDragging={dragPath === link.to}
                    isOver={overPath === `${section.id}:${link.to}`}
                    onHandleDown={() => setDragEnabled(true)}
                    onDragStart={(event) => {
                      if (dragGroup) return;
                      setDragPath(link.to);
                      event.dataTransfer.effectAllowed = "move";
                      event.dataTransfer.setData("text/plain", link.to);
                    }}
                    onDragOver={(event) => {
                      if (!dragPath || dragGroup || dragPath === link.to) return;
                      event.preventDefault();
                      event.dataTransfer.dropEffect = "move";
                      setOverPath(`${section.id}:${link.to}`);
                    }}
                    onDrop={(event) => {
                      event.preventDefault();
                      const from = event.dataTransfer.getData("text/plain") || dragPath;
                      if (from) moveLink(section.id, from, link.to);
                      setDragPath(null);
                      setOverPath(null);
                      setDragEnabled(false);
                    }}
                    onDragEnd={() => {
                      setDragPath(null);
                      setOverPath(null);
                      setDragEnabled(false);
                    }}
                  />
                ))}
              </div>
            </div>
          ))}
          {groups.length === 0 ? (
            <p className="px-3 py-4 text-[11px] leading-relaxed text-slate-500">
              No view matches “{search}”.
            </p>
          ) : null}
          {isAdmin ? (
            <div className="mt-1 px-2.5">
              <button
                type="button"
                onClick={resetOrder}
                className="text-[10px] font-medium text-slate-500 underline-offset-2 transition-colors hover:text-accent hover:underline"
              >
                Reset menu order
              </button>
              {shared?.updated_by ? (
                <p className="mt-1 text-[9.5px] text-slate-600">
                  Shared order set by {shared.updated_by}
                </p>
              ) : null}
            </div>
          ) : null}
        </nav>

        <div className="relative border-t border-white/[0.08] px-4 py-3.5">
          {locked ? (
            <>
              <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-slate-600">
                Signed in
              </p>
              <p className="mt-1 truncate text-[12px] font-semibold text-white" title={identity}>
                {identity}
              </p>
              <p className="mt-0.5 truncate text-[10px] text-slate-400">
                {roleLine}
              </p>
              <p className="mt-2 text-[10px] leading-relaxed text-slate-500">
                {profile && !profile.found
                  ? "No staff row for this email, so the menu is view only. Ask an admin to add your email on the Staff & roles page."
                  : "The role saved in Supabase decides this menu."}
              </p>
              <div className="mt-3 flex items-center justify-between gap-2 border-t border-white/[0.07] pt-2.5">
                <p className="min-w-0 truncate font-mono text-[10px] text-slate-500" title={actor}>
                  {actor}
                </p>
                <button
                  type="button"
                  className="shrink-0 text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500 transition-colors duration-200 hover:text-accent"
                  onClick={() => void signOut()}
                >
                  Sign out
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-slate-600">
                Working role
              </p>
              <div className="mt-1.5">
                <RoleSwitch />
              </div>
              <p className="mt-2 text-[10px] leading-relaxed text-slate-500">{ROLE_HINTS[role]}</p>
              <div className="mt-3 flex items-center justify-between gap-2 border-t border-white/[0.07] pt-2.5">
                <p className="min-w-0 truncate text-[11px] text-slate-300" title={actor}>
                  {enabled ? actor : "Local session"}
                </p>
                {enabled ? (
                  <button
                    type="button"
                    className="shrink-0 text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500 transition-colors duration-200 hover:text-accent"
                    onClick={() => void signOut()}
                  >
                    Sign out
                  </button>
                ) : null}
              </div>
            </>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-line bg-white/75 px-4 shadow-[0_1px_0_rgba(255,255,255,0.6)] backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              className="btn-secondary shrink-0 px-2.5 py-1 text-[11px] lg:hidden"
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen((v) => !v)}
            >
              {mobileOpen ? "Close" : "Menu"}
            </button>
            <img
              src="/atlas-logo.jpg"
              alt="ATLAS"
              className="h-7 w-auto rounded lg:hidden"
              width={41}
              height={28}
            />
            <span className="hidden items-center gap-1.5 text-[11px] text-slate-400 lg:flex">
              <span
                className="h-2 w-2 rounded-full bg-emerald-grad shadow-[0_0_0_3px_rgba(16,185,129,0.18)]"
                aria-hidden
              />
              Live
            </span>
            <span aria-hidden className="hidden h-3 w-px bg-line lg:block" />
            <span className="hidden rounded-md bg-violet-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-violet-700 sm:inline">
              {current?.code ?? "01"}
            </span>
            <p className="truncate text-[12px] font-semibold text-ink">
              {current?.label ?? "Workspace"}
            </p>
            <span className="hidden font-mono text-[11px] text-slate-400 sm:inline">{today}</span>
          </div>
          <div className="flex items-center gap-2.5">
            {sections.includes("data") && myEmail ? (
              <div ref={notifRef} className="relative shrink-0">
                <button
                  type="button"
                  aria-label={unseenNotifs.length ? `Notifications, ${unseenNotifs.length} new` : "Notifications"}
                  aria-expanded={notifOpen}
                  title="Notifications"
                  className="btn-secondary relative grid h-8 w-8 place-items-center rounded-full px-0"
                  onClick={() => setNotifOpen((v) => !v)}
                >
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                    <path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8" />
                    <path d="M13.7 21a2 2 0 0 1-3.4 0" />
                  </svg>
                  {unseenNotifs.length ? (
                    <span className="absolute -right-1 -top-1 grid min-h-4 min-w-4 place-items-center rounded-full bg-rose-600 px-1 font-mono text-[9px] font-bold leading-none text-white">
                      {unseenNotifs.length > 99 ? "99+" : unseenNotifs.length}
                    </span>
                  ) : null}
                </button>
                {notifOpen ? (
                  <div className="absolute right-0 top-full z-30 mt-2 w-[min(340px,calc(100vw-2rem))] overflow-hidden rounded-panel border border-line bg-paper shadow-drawer">
                    <div className="flex items-center justify-between gap-2 border-b border-line px-3.5 py-2.5">
                      <p className="text-[12px] font-semibold text-ink">Notifications</p>
                      {unseenNotifs.length ? (
                        <button type="button" className="text-[11px] font-semibold text-accent hover:underline" onClick={markAllSeen}>
                          Mark all seen
                        </button>
                      ) : null}
                    </div>
                    <div className="max-h-[min(60dvh,420px)] overflow-y-auto">
                      {notifItems.length === 0 ? (
                        <p className="px-3.5 py-5 text-center text-[11.5px] leading-relaxed text-slate-500">
                          No ticket alerts for you right now.
                        </p>
                      ) : (
                        <ul className="divide-y divide-[#f0eef9]">
                          {notifItems.slice(0, 20).map((item) => {
                            const unseen = !seenKeys.includes(item.key);
                            return (
                              <li key={item.key}>
                                <NavLink
                                  to={`/support?ticket=${item.ticket.ticket_id}`}
                                  onClick={() => markOneSeen(item)}
                                  className="block px-3.5 py-2.5 transition-colors hover:bg-[#f5f2ff]"
                                >
                                  <span className="flex items-center gap-1.5">
                                    <span className={`rounded-full px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wide ${item.kind === "tagged" ? "bg-accent/15 text-[#5a37d6]" : "bg-emerald-100 text-emerald-800"}`}>
                                      {item.kind === "tagged" ? "Tagged to you" : "Update on your ticket"}
                                    </span>
                                    {unseen ? <span className="h-1.5 w-1.5 rounded-full bg-rose-600" aria-hidden /> : null}
                                    <span className="ml-auto shrink-0 font-mono text-[9.5px] tabular-nums text-slate-400">
                                      {formatDateTime(item.when)}
                                    </span>
                                  </span>
                                  <span className="mt-1 block truncate text-[12px] font-semibold text-ink">
                                    {item.ticket.ticket_code} · {item.ticket.subject}
                                  </span>
                                  <span className="mt-0.5 block truncate text-[11px] text-slate-500">
                                    {item.ticket.from_department} → {item.ticket.to_department}
                                    {item.ticket.order_no ? ` · ${item.ticket.order_no}` : ""} · {item.ticket.status}
                                  </span>
                                </NavLink>
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
            {locked ? (
              <div className="flex items-center gap-2">
                <span
                  aria-hidden
                  className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent-grad font-mono text-[10px] font-semibold uppercase text-white shadow-[0_4px_10px_-4px_rgba(109,74,255,0.9)]"
                >
                  {initialsOf(identity)}
                </span>
                <div className="hidden min-w-0 leading-tight sm:block">
                  <p className="max-w-[170px] truncate text-[11.5px] font-semibold text-ink" title={identity}>
                    {identity}
                  </p>
                  <p className="max-w-[170px] truncate text-[10px] text-slate-500" title={roleLine}>
                    {roleLine}
                  </p>
                </div>
              </div>
            ) : (
              <>
                <span className="hidden max-w-[200px] truncate text-[11px] text-slate-500 md:inline">
                  {enabled ? actor : "Local session"}
                </span>
                <div className="w-[132px]">
                  <RoleSwitch compact />
                </div>
              </>
            )}
            {!writable ? (
              <span className="hidden rounded-full border border-line bg-paper px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.06em] text-slate-500 sm:inline">
                View only
              </span>
            ) : null}
            {enabled ? (
              <button
                type="button"
                className="btn-secondary px-2.5 py-1 text-[11px]"
                onClick={() => void signOut()}
              >
                Sign out
              </button>
            ) : null}
          </div>
        </header>

        {mobileOpen ? (
          <div className="border-b border-line bg-brand-grad px-3 py-3 lg:hidden">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Find a view"
              aria-label="Find a view"
              className="mb-3 w-full rounded-lg border border-white/10 bg-white/[0.06] px-2.5 py-1.5 text-[12px] text-white outline-none placeholder:text-slate-500"
            />
            {groups.map((section) => (
              <div key={section.id} className="mb-3 last:mb-0">
                <p className="px-1 pb-1 text-[9px] font-semibold uppercase tracking-[0.16em] text-slate-500">{section.label}</p>
                <div className="space-y-0.5">
                  {section.links.map((link) => {
                    const b = badgeFor(link.to);
                    return (
                      <NavLink
                        key={link.to}
                        to={link.to}
                        end={link.end}
                        onClick={() => setMobileOpen(false)}
                        className={({ isActive }) => `flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-[12.5px] ${isActive ? "bg-white/10 font-semibold text-white" : "text-slate-300 hover:text-white"}`}
                      >
                        <span className="min-w-0 flex-1 truncate">{link.label}</span>
                        {b ? <span className="rounded-full bg-rose-600 px-1.5 py-px font-mono text-[9.5px] font-bold text-white">{b > 99 ? "99+" : b}</span> : null}
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        ) : null}

        <nav className="flex gap-1 overflow-x-auto border-b border-line bg-brand-grad px-2 py-1.5 lg:hidden">
          {allLinks.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.end}
              onClick={() => prefetchPath(link.to)}
              className={({ isActive }) =>
                `whitespace-nowrap rounded-md px-2.5 py-1.5 text-[11.5px] font-medium transition-[background-color,color,box-shadow] duration-200 ease-micro ${
                  isActive
                    ? "bg-accent-grad text-white shadow-[0_6px_14px_-8px_rgba(109,74,255,0.9)]"
                    : "text-indigo-100/60 hover:text-white"
                }`
              }
            >
              {link.label}
            </NavLink>
          ))}
        </nav>

        <main
          key={location.pathname}
          className="mx-auto w-full max-w-[1440px] flex-1 animate-fade-up px-4 py-6 sm:px-6 sm:py-7"
        >
          <Outlet />
        </main>
      </div>

      <Assistant />
      <CommandPalette />
    </div>
  );
}
