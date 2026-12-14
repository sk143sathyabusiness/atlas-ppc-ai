import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

import { useProfile } from "../api/hooks";
import type { ProfilePayload, StaffRole } from "../lib/types";
import { useAuth } from "./AuthContext";

/** The role saved on the staff row in Supabase. */
export type Role = StaffRole;

/** Left-menu groups. The role decides which groups a person can open. */
export type Section = "workflow" | "execution" | "stages" | "tna" | "data" | "admin";

/** Highest access first, so the picker and the admin list read the same way. */
export const ROLES: Role[] = [
  "admin",
  "ppc_general_manager",
  "ppc_senior_manager",
  "management",
  "ppc_manager",
  "ppc_executive",
  "merchandiser",
  "buyer",
  "client",
  "viewer",
];

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Admin",
  ppc_general_manager: "PPC general manager",
  ppc_senior_manager: "PPC senior manager",
  management: "Management",
  ppc_manager: "PPC manager",
  ppc_executive: "PPC executive",
  merchandiser: "Merchandiser",
  buyer: "Buyer",
  client: "Client",
  viewer: "Viewer",
};

export const ROLE_HINTS: Record<Role, string> = {
  admin: "Every section, plus the Staff & roles page.",
  ppc_general_manager: "Every section. No staff role changes.",
  ppc_senior_manager: "Every section. No staff role changes.",
  management: "Overview, orders, TNA and data views. Read only.",
  ppc_manager: "Every section. No staff role changes.",
  ppc_executive: "Orders, production stages and TNA.",
  merchandiser: "Orders, stages, TNA and data in.",
  buyer: "Orders and queries. View only.",
  client: "Order progress and queries. View only.",
  viewer: "Overview, orders and TNA. View only.",
};

const ALL_SECTIONS: Section[] = ["workflow", "execution", "stages", "tna", "data"];
const READ_SECTIONS: Section[] = ["workflow", "execution", "tna"];

export const ROLE_SECTIONS: Record<Role, Section[]> = {
  admin: [...ALL_SECTIONS, "admin"],
  ppc_general_manager: ALL_SECTIONS,
  ppc_senior_manager: ALL_SECTIONS,
  management: ["workflow", "execution", "tna", "data"],
  ppc_manager: ALL_SECTIONS,
  ppc_executive: ["workflow", "execution", "stages", "tna"],
  merchandiser: ALL_SECTIONS,
  buyer: READ_SECTIONS,
  client: READ_SECTIONS,
  viewer: READ_SECTIONS,
};

/** Roles that may change data, not only read it. */
const WRITE_ROLES: Role[] = [
  "admin",
  "ppc_general_manager",
  "ppc_senior_manager",
  "ppc_manager",
  "ppc_executive",
  "merchandiser",
];

export function canWrite(role: Role): boolean {
  return WRITE_ROLES.includes(role);
}

type RoleValue = {
  role: Role;
  setRole: (role: Role) => void;
  sections: Section[];
  writable: boolean;
  /** True only for the admin role (staff role changes). */
  isAdmin: boolean;
  /** True when the role comes from the account and cannot be switched here. */
  locked: boolean;
  /** Name, role and department of the signed-in staff user. */
  profile: ProfilePayload | null;
};

const RoleContext = createContext<RoleValue | null>(null);
const STORAGE_KEY = "atlas-role";

/** A new user, or an unknown role, reads as view only. */
const FALLBACK_ROLE: Role = "viewer";

function asRole(value: string | null | undefined): Role | null {
  return value && (ROLES as string[]).includes(value) ? (value as Role) : null;
}

function initialRole(): Role {
  try {
    const stored = localStorage.getItem(STORAGE_KEY) as Role | null;
    const valid = asRole(stored);
    if (valid) return valid;
  } catch {
    // storage unavailable in private mode
  }
  return "admin";
}

export function RoleProvider({ children }: { children: ReactNode }) {
  const { enabled, session } = useAuth();
  const signedIn = enabled && Boolean(session);
  const profileQuery = useProfile(signedIn);
  const [localRole, setLocalRole] = useState<Role>(initialRole);

  const profile = signedIn ? (profileQuery.data ?? null) : null;

  // Signed in: the buyer_contacts row owns the role. While the profile loads,
  // or when the row has no valid role, the user gets the read-only default —
  // never the local admin default.
  const role: Role = signedIn ? (asRole(profile?.role) ?? FALLBACK_ROLE) : localRole;

  function setRole(next: Role) {
    if (signedIn) return;
    setLocalRole(next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // storage unavailable in private mode
    }
  }

  const value = useMemo<RoleValue>(
    () => ({
      role,
      setRole,
      sections: ROLE_SECTIONS[role],
      writable: canWrite(role),
      isAdmin: role === "admin",
      locked: signedIn,
      profile,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [role, signedIn, profile],
  );

  return <RoleContext.Provider value={value}>{children}</RoleContext.Provider>;
}

export function useRole(): RoleValue {
  const value = useContext(RoleContext);
  if (!value) throw new Error("useRole must be used inside RoleProvider");
  return value;
}
