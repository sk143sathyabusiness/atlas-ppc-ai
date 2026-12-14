import { useState, type FormEvent } from "react";

import { useAddStaff, useStaff, useSyncStaff, useUpdateStaff } from "../api/hooks";
import {
  ROLE_HINTS,
  ROLE_LABELS,
  ROLE_SECTIONS,
  ROLES,
  useRole,
  type Role,
} from "../auth/RoleContext";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel, Pill } from "../components/ui";
import type { StaffMember } from "../lib/types";

const SECTION_LABELS: Record<string, string> = {
  workflow: "Workflow",
  execution: "Orders",
  stages: "Stages",
  tna: "TNA",
  data: "Data & people",
  admin: "Admin",
};

function accessText(role: string): string {
  const sections = ROLE_SECTIONS[role as Role] ?? [];
  return sections.map((section) => SECTION_LABELS[section] ?? section).join(" · ");
}

function AddPerson() {
  const addStaff = useAddStaff();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [department, setDepartment] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [note, setNote] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setNote("");
    try {
      const saved = await addStaff.mutateAsync({
        email: email.trim(),
        contact_name: name.trim(),
        department: department.trim(),
        role,
      });
      setNote(`${saved.email || email.trim()} now has the ${ROLE_LABELS[role]} role.`);
      setEmail("");
      setName("");
      setDepartment("");
      setRole("viewer");
    } catch (error) {
      setNote(error instanceof Error ? error.message : "The person was not saved.");
    }
  }

  return (
    <Panel
      title="Add a person"
      subtitle="Use the email they sign in with. A new person starts as Viewer."
    >
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={onSubmit}>
        <label className="block">
          <span className="label">Sign-in email</span>
          <input
            className="field"
            type="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="name@company.com"
          />
        </label>
        <label className="block">
          <span className="label">Full name</span>
          <input
            className="field"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Ram Kumar"
          />
        </label>
        <label className="block">
          <span className="label">Department</span>
          <input
            className="field"
            value={department}
            onChange={(event) => setDepartment(event.target.value)}
            placeholder="PPC"
          />
        </label>
        <label className="block">
          <span className="label">Role</span>
          <select
            className="field"
            value={role}
            onChange={(event) => setRole(event.target.value as Role)}
          >
            {ROLES.map((item) => (
              <option key={item} value={item}>
                {ROLE_LABELS[item]}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-end gap-2 sm:col-span-2">
          <button
            type="submit"
            className="btn-primary px-3 py-1.5 text-[11.5px]"
            disabled={addStaff.isPending || !email.trim()}
          >
            {addStaff.isPending ? "Saving..." : "Add or update person"}
          </button>
          <p className="text-[11px] text-slate-500">{note}</p>
        </div>
      </form>
    </Panel>
  );
}

function PersonRow({ person }: { person: StaffMember }) {
  const updateStaff = useUpdateStaff();
  const [note, setNote] = useState("");
  const current = (ROLES as string[]).includes(person.role) ? (person.role as Role) : "viewer";

  async function onChange(role: Role) {
    setNote("");
    try {
      await updateStaff.mutateAsync({ id: person.id, role });
      setNote(`Saved: ${ROLE_LABELS[role]}.`);
    } catch (error) {
      setNote(error instanceof Error ? error.message : "Not saved.");
    }
  }

  return (
    <tr>
      <td>
        <p className="font-medium text-ink">{person.contact_name || "—"}</p>
        <p className="font-mono text-[11px] text-slate-500">{person.email}</p>
      </td>
      <td className="text-[12px] text-slate-600">{person.department || "—"}</td>
      <td>
        <select
          className="field max-w-[210px] py-1 text-[11.5px]"
          value={current}
          disabled={updateStaff.isPending}
          onChange={(event) => void onChange(event.target.value as Role)}
          aria-label={`Role for ${person.email}`}
        >
          {ROLES.map((item) => (
            <option key={item} value={item}>
              {ROLE_LABELS[item]}
            </option>
          ))}
        </select>
        {person.role && !(ROLES as string[]).includes(person.role) ? (
          <p className="mt-1 text-[10.5px] text-amber-700">
            Saved value “{person.role}” is not a known role. Reads as Viewer.
          </p>
        ) : null}
        {note ? <p className="mt-1 text-[10.5px] text-slate-500">{note}</p> : null}
      </td>
      <td className="text-[11px] text-slate-500">{accessText(current)}</td>
    </tr>
  );
}

export default function StaffRoles() {
  const { isAdmin } = useRole();
  const staff = useStaff(isAdmin);
  const syncStaff = useSyncStaff();
  const [syncNote, setSyncNote] = useState("");

  async function onSync() {
    setSyncNote("");
    try {
      const result = await syncStaff.mutateAsync();
      const added = result.added.length;
      setSyncNote(
        added === 0
          ? `No new person. ${result.skipped} already listed.`
          : `Added ${added} person${added === 1 ? "" : "s"} as Viewer. ${result.skipped} already listed.`,
      );
    } catch (error) {
      setSyncNote(error instanceof Error ? error.message : "Import failed.");
    }
  }

  if (!isAdmin) {
    return (
      <>
        <PageHeader
          title="Staff & roles"
          subtitle="Only an admin can change the role of a staff member."
        />
        <EmptyState
          title="You do not have the admin role"
          hint="Ask the admin to open this page and set your role."
          action={
            <a className="btn-secondary px-3 py-1.5 text-[11.5px]" href="/">
              Go to Overview
            </a>
          }
        />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Staff & roles"
        subtitle="Check the name and role of each person. The role decides the left menu of that person."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-secondary px-3 py-1.5 text-[11.5px]"
              onClick={() => void staff.refetch()}
            >
              Refresh
            </button>
            <button
              type="button"
              className="btn-primary px-3 py-1.5 text-[11.5px]"
              onClick={() => void onSync()}
              disabled={syncStaff.isPending}
            >
              {syncStaff.isPending ? "Importing..." : "Import sign-in users"}
            </button>
          </div>
        }
      />

      <div className="grid gap-4">
        {syncNote ? (
          <p className="rounded-tile border border-line bg-paper px-3 py-2 text-[11.5px] text-slate-600">
            {syncNote}
          </p>
        ) : null}
        <Panel
          title="People"
          subtitle="Change the role in the list. The menu of that person changes after they reload the page. A user created in Supabase Authentication gets a Viewer row on the first sign-in, or with Import sign-in users."
          flush
        >
          {staff.isLoading ? (
            <Loading label="Loading staff" />
          ) : staff.error ? (
            <div className="p-4">
              <ErrorNote error={staff.error} onRetry={() => void staff.refetch()} />
              <p className="mt-2 text-[11px] text-slate-500">
                If this page says the table has no role column, run
                backend/sql/staff_roles.sql in the Supabase SQL editor first.
              </p>
            </div>
          ) : (staff.data?.people.length ?? 0) === 0 ? (
            <EmptyState
              title="No internal person yet"
              hint="Add the first person below, or run step 5 of backend/sql/staff_roles.sql to make yourself the admin."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th>Person</th>
                    <th>Department</th>
                    <th>Role</th>
                    <th>Can open</th>
                  </tr>
                </thead>
                <tbody>
                  {staff.data?.people.map((person) => (
                    <PersonRow key={person.id} person={person} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <AddPerson />

        <Panel title="What each role opens" subtitle="View only roles cannot change data.">
          <ul className="grid gap-2 sm:grid-cols-2">
            {ROLES.map((role) => (
              <li
                key={role}
                className="rounded-tile border border-line bg-paper px-3 py-2"
              >
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-semibold text-ink">{ROLE_LABELS[role]}</span>
                  {role === "admin" ? <Pill tone="info">Admin</Pill> : null}
                </div>
                <p className="mt-1 text-[11px] text-slate-500">{ROLE_HINTS[role]}</p>
                <p className="mt-1 text-[10.5px] text-slate-400">{accessText(role)}</p>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </>
  );
}
