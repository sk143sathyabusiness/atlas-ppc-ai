import { useState, type FormEvent } from "react";

import { useQueryClient } from "@tanstack/react-query";

import {
  useContacts,
  useContactsImport,
  useCreateContact,
  useCreateShareLink,
  useDeleteContact,
  useRevokeShareLink,
  useSendShareLink,
  useShareLinks,
} from "../api/hooks";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel, Pill } from "../components/ui";
import { RefreshButton } from "../components/ui";
import { formatDate } from "../lib/format";

const CONTACT_IMPORT_TEMPLATES: Record<string, string> = {
  internal: "Name,Email,Department\nRam Kumar,ram@company.com,Production\n",
  client: "Name,Buyer,Email\nRam Kumar,ACME Textiles,ram@company.com\n",
  merchandiser: "Name,Buyer,Email\nRam Kumar,ACME Textiles,ram@company.com\n",
};

function ContactsImportPanel() {
  const importContacts = useContactsImport();
  const queryClient = useQueryClient();
  const [type, setType] = useState("client");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<string>("");

  function downloadTemplate() {
    const blob = new Blob([CONTACT_IMPORT_TEMPLATES[type] ?? ""], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${type}-contacts-template.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function onImport(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    try {
      const outcome = await importContacts.mutateAsync({ type, file });
      setResult(
        `Imported ${outcome.imported}, updated ${outcome.updated}, skipped ${outcome.skipped.length}.`,
      );
      if (outcome.warnings.length) {
        setResult(
          `${result ? result + " " : ""}${outcome.warnings
            .map((w) => `Warning: ${w.buyer} has no orders.`)
            .join(" ")}`,
        );
      }
      await queryClient.invalidateQueries({ queryKey: ["contacts"] });
    } catch (error) {
      setResult(error instanceof Error ? error.message : "Import failed.");
    }
  }

  return (
    <Panel title="CSV import" subtitle="Import existing buyer contacts">
      <form className="space-y-2" onSubmit={onImport}>
        <label className="block">
          <span className="label">Contact type</span>
          <select className="field" value={type} onChange={(event) => setType(event.target.value)}>
            <option value="internal">internal</option>
            <option value="client">client</option>
            <option value="merchandiser">merchandiser</option>
          </select>
        </label>
        <label className="block">
          <span className="label">CSV file</span>
          <input
            className="field"
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
        <div className="flex gap-2">
          <button type="button" className="btn-secondary px-2 py-1 text-[11px]" onClick={downloadTemplate}>
            Download template
          </button>
          <button type="submit" className="btn-primary px-2 py-1 text-[11px]" disabled={!file || importContacts.isPending}>
            {importContacts.isPending ? "Importing..." : "Import CSV"}
          </button>
        </div>
      </form>
      {result ? <p className="mt-2 text-[11px] text-slate-500">{result}</p> : null}
    </Panel>
  );
}

function ShareLinks({ orderKey }: { orderKey: string }) {
  const links = useShareLinks(orderKey);
  const revoke = useRevokeShareLink();
  const send = useSendShareLink();
  const [emails, setEmails] = useState("");
  const [note, setNote] = useState("");

  async function onSend(token: string) {
    setNote("");
    const list = emails.split(",").map((value) => value.trim()).filter(Boolean);
    if (!list.length) {
      setNote("Enter one or more emails (comma separated) first.");
      return;
    }
    try {
      const result = await send.mutateAsync({ token, emails: list });
      setNote(
        `Sent ${result.sent}, skipped ${result.skipped}, failed ${result.failed}. Link: ${result.url}`,
      );
    } catch (error) {
      setNote(error instanceof Error ? error.message : "Send failed.");
    }
  }

  if (links.isLoading) return <Loading label="Loading links" />;
  if (links.error) return <ErrorNote error={links.error} />;
  const rows = links.data ?? [];
  if (!rows.length) return <EmptyState title="No share links yet" hint="Create one below." />;

  return (
    <div className="space-y-2">
      {rows.map((link) => (
        <div key={link.token} className="border border-line px-3 py-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <a
                href={link.url}
                target="_blank"
                rel="noreferrer"
                className="block truncate font-mono text-[12px] font-semibold text-accent hover:underline"
              >
                {link.url}
              </a>
              <p className="text-[11px] text-slate-500">
                {link.buyer || "—"} · created {formatDate(link.created_at)} · expires{" "}
                {link.expires_at ? formatDate(link.expires_at) : "never"}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Pill tone={link.active ? "good" : link.revoked ? "bad" : "warn"}>
                {link.revoked ? "revoked" : link.expired ? "expired" : "active"}
              </Pill>
              <button
                type="button"
                className="btn-secondary px-2 py-1 text-[11px]"
                onClick={() => void navigator.clipboard.writeText(link.url)}
              >
                Copy
              </button>
              {link.active ? (
                <>
                  <button
                    type="button"
                    className="btn-secondary px-2 py-1 text-[11px]"
                    disabled={send.isPending}
                    onClick={() => void onSend(link.token)}
                  >
                    Email
                  </button>
                  <button
                    type="button"
                    className="btn-secondary px-2 py-1 text-[11px] text-rose-600"
                    disabled={revoke.isPending}
                    onClick={() => revoke.mutate(link.token)}
                  >
                    Revoke
                  </button>
                </>
              ) : null}
            </div>
          </div>
        </div>
      ))}
      <label className="block">
        <span className="label">Send link to (comma separated emails)</span>
        <input
          className="field"
          value={emails}
          onChange={(event) => setEmails(event.target.value)}
          placeholder="buyer@company.com, merchandiser@company.com"
        />
      </label>
      {note ? <p className="text-[11px] text-slate-500">{note}</p> : null}
    </div>
  );
}

export default function Contacts() {
  const [personType, setPersonType] = useState("");
  const contacts = useContacts(undefined, personType || undefined);
  const create = useCreateContact();
  const remove = useDeleteContact();
  const createLink = useCreateShareLink();

  const [buyer, setBuyer] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [contactType, setContactType] = useState<"internal" | "client" | "merchandiser">("client");
  const [department, setDepartment] = useState("");
  const [orderKey, setOrderKey] = useState("");
  const [orderNo, setOrderNo] = useState("");
  const [linkBuyer, setLinkBuyer] = useState("");
  const [message, setMessage] = useState("");

  async function addContact(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      await create.mutateAsync({
        buyer,
        contact_name: name,
        email,
        person_type: contactType,
        department,
      });
      setBuyer("");
      setName("");
      setEmail("");
      setDepartment("");
      setMessage("Contact saved.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Save failed.");
    }
  }

  async function makeLink(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      const link = await createLink.mutateAsync({
        order_key: orderKey,
        order_no: orderNo || orderKey,
        buyer: linkBuyer,
      });
      setMessage(`Link ready: ${link.url}`);
      setOrderKey("");
      setOrderNo("");
      setLinkBuyer("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not create link.");
    }
  }

  return (
    <>
      <PageHeader
        title="Buyer contacts"
        subtitle="Keep buyer emails here, then create and send a shareable portal link per order."
        step="client"
        source="buyer contact list · emails used for portal access"
        actions={
          <RefreshButton onRefresh={() => void contacts.refetch()} />
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-500">
          Filter:
        </span>
        <select
          className="field w-auto"
          value={personType}
          onChange={(event) => setPersonType(event.target.value)}
        >
          <option value="">All types</option>
          <option value="internal">internal</option>
          <option value="client">client</option>
          <option value="merchandiser">merchandiser</option>
        </select>
      </div>

      <ContactsImportPanel />

      <div className="grid gap-3 lg:grid-cols-2">
        <Panel title="Contacts" subtitle={`${contacts.data?.length ?? 0} saved`}>
          {contacts.isLoading ? (
            <Loading label="Loading contacts" />
          ) : contacts.error ? (
            <ErrorNote error={contacts.error} />
          ) : (contacts.data ?? []).length === 0 ? (
            <EmptyState title="No contacts yet" hint="Add the first buyer contact." />
          ) : (
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th>Buyer</th>
                    <th>Name</th>
                    <th>Email</th>
                    <th>Type</th>
                    <th>Buyers</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {contacts.data?.map((row) => (
                    <tr key={row.id}>
                      <td className="font-medium">{row.buyer}</td>
                      <td>{row.contact_name || "-"}</td>
                      <td className="font-mono text-[12px]">{row.email}</td>
                      <td>{row.person_type ?? "client"}</td>
                      <td>{(row.buyers ?? []).join(", ") || (row.buyer ? row.buyer : "-")}</td>
                      <td className="text-right">
                        <button
                          type="button"
                          className="btn-secondary px-2 py-0.5 text-[11px] text-rose-600"
                          disabled={remove.isPending}
                          onClick={() => remove.mutate(row.id)}
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <form className="mt-3 border-t border-line pt-3" onSubmit={addContact}>
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="block">
                <span className="label">Buyer (required for client/merchandiser)</span>
                <input
                  className="field"
                  value={buyer}
                  onChange={(event) => setBuyer(event.target.value)}
                  placeholder="Buyer name"
                />
              </label>
              <label className="block">
                <span className="label">Contact name</span>
                <input
                  className="field"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Ram Kumar"
                />
              </label>
              <label className="block">
                <span className="label">Email</span>
                <input
                  type="email"
                  className="field"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="buyer@company.com"
                  required
                />
              </label>
            </div>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <label className="block">
                <span className="label">Type</span>
                <select
                  className="field"
                  value={contactType}
                  onChange={(event) => setContactType(event.target.value as typeof contactType)}
                >
                  <option value="internal">internal</option>
                  <option value="client">client</option>
                  <option value="merchandiser">merchandiser</option>
                </select>
              </label>
              <label className="block">
                <span className="label">Department</span>
                <input
                  className="field"
                  value={department}
                  onChange={(event) => setDepartment(event.target.value)}
                  placeholder="Production"
                />
              </label>
            </div>
            <button type="submit" className="btn-primary mt-2" disabled={create.isPending}>
              {create.isPending ? "Saving..." : "Add contact"}
            </button>
          </form>
        </Panel>

        <div className="space-y-3">
          <Panel title="Create share link" subtitle="Token link, valid 30 days, revocable">
            <form onSubmit={makeLink}>
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="block">
                  <span className="label">Order no</span>
                  <input
                    className="field font-mono"
                    value={orderNo}
                    onChange={(event) => setOrderNo(event.target.value)}
                    placeholder="39-1234"
                  />
                </label>
                <label className="block">
                  <span className="label">Buyer (optional)</span>
                  <input
                    className="field"
                    value={linkBuyer}
                    onChange={(event) => setLinkBuyer(event.target.value)}
                    placeholder="Buyer name"
                  />
                </label>
              </div>
              <label className="mt-2 block">
                <span className="label">Order key (as in the URL)</span>
                <input
                  className="field font-mono"
                  value={orderKey}
                  onChange={(event) => setOrderKey(event.target.value)}
                  placeholder="391234"
                  required
                />
              </label>
              <button type="submit" className="btn-primary mt-2" disabled={createLink.isPending}>
                {createLink.isPending ? "Creating..." : "Create link"}
              </button>
            </form>
            {message ? <p className="mt-2 text-[11px] text-slate-600">{message}</p> : null}
          </Panel>

          <Panel flush title="Share links" subtitle="Newest first">
            <div className="p-3">
              <ShareLinks orderKey="" />
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
