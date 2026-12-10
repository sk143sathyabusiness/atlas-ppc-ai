import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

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
};

const RoleContext = createContext<RoleValue | null>(null);
const STORAGE_KEY = "atlas-role";

function initialRole(): Role {
  try {
    const stored = localStorage.getItem(STORAGE_KEY) as Role | null;
    if (stored && ROLES.includes(stored)) return stored;
  } catch {
    // storage unavailable in private mode
  }
  return "coordinator";
}

export function RoleProvider({ children }: { children: ReactNode }) {
  const [role, setRoleState] = useState<Role>(initialRole);

  function setRole(next: Role) {
    setRoleState(next);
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
    }),
    [role],
  );

  return <RoleContext.Provider value={value}>{children}</RoleContext.Provider>;
}

export function useRole(): RoleValue {
  const value = useContext(RoleContext);
  if (!value) throw new Error("useRole must be used inside RoleProvider");
  return value;
}
