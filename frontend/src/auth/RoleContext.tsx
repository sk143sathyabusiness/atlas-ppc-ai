import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

import { useProfile } from "../api/hooks";
import type { ProfilePayload } from "../lib/types";
import { useAuth } from "./AuthContext";

export type Role = "client" | "buyer" | "merchandiser" | "coordinator";

export type Section = "workflow" | "execution" | "stages" | "tna" | "data" | "people";

export const ROLES: Role[] = ["client", "buyer", "merchandiser", "coordinator"];

export const ROLE_LABELS: Record<Role, string> = {
  client: "Client",
  buyer: "Buyer",
  merchandiser: "Merchandiser",
  coordinator: "Coordinator",
};

export const ROLE_HINTS: Record<Role, string> = {
  client: "Follow progress and open buyer queries. View only.",
  buyer: "Track orders, delivery watchlist and buyer queries. View only.",
  merchandiser: "Run the production stages, TNA and stage uploads.",
  coordinator: "Full production control, contacts and data ingest.",
};

export const ROLE_SECTIONS: Record<Role, Section[]> = {
  client: ["workflow", "execution", "tna", "people"],
  buyer: ["workflow", "execution", "tna", "people"],
  merchandiser: ["workflow", "execution", "stages", "tna", "data", "people"],
  coordinator: ["workflow", "execution", "stages", "tna", "data", "people"],
};

export function canWrite(role: Role): boolean {
  return role === "merchandiser" || role === "coordinator";
}

type RoleValue = {
  role: Role;
  setRole: (role: Role) => void;
  sections: Section[];
  writable: boolean;
  /** True when the role comes from the account and cannot be switched here. */
  locked: boolean;
  /** Name, role and department of the signed-in staff user. */
  profile: ProfilePayload | null;
};

const RoleContext = createContext<RoleValue | null>(null);
const STORAGE_KEY = "atlas-role";

/** Unknown roles read as view only, never as an elevated role. */
const FALLBACK_ROLE: Role = "buyer";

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
  return "coordinator";
}

export function RoleProvider({ children }: { children: ReactNode }) {
  const { enabled, session } = useAuth();
  const signedIn = enabled && Boolean(session);
  const profileQuery = useProfile(signedIn);
  const [localRole, setLocalRole] = useState<Role>(initialRole);

  const profile = signedIn ? (profileQuery.data ?? null) : null;

  // Signed in: the buyer_contacts row owns the role. While the profile loads,
  // or when the row has no valid role, the user gets the read-only default —
  // never the local coordinator default.
  const role: Role = signedIn
    ? (asRole(profile?.role) ?? FALLBACK_ROLE)
    : localRole;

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
