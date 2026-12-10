import { useState, type FormEvent } from "react";

import {
  useCreateTicket,
  useTagTicket,
  useTicketEvents,
  useTicketMeta,
  useTickets,
  useTransitionTicket,
} from "../api/hooks";
import { EmptyState, ErrorNote, KpiCard, Loading, PageHeader, Panel, Pill } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import type { TicketOfficial, TicketPriority, TicketRow, TicketStatus } from "../lib/types";

const STATUS_TONE: Record<TicketStatus, "neutral" | "warn" | "bad" | "good" | "info"> = {
  Open: "warn",
  "In Progress": "info",
  Escalated: "bad",
  Resolved: "good",
  Closed: "neutral",
};

const NEXT_STATUSES: Record<TicketStatus, TicketStatus[]> = {
  Open: ["In Progress", "Escalated", "Resolved", "Closed"],
  "In Progress": ["Escalated", "Resolved", "Closed", "Open"],
  Escalated: ["In Progress", "Resolved", "Closed"],
  Resolved: ["Closed", "Open", "In Progress"],
  Closed: ["Open"],
};

function deadlinePill(ticket: TicketRow) {
  if (!ticket.has_deadline || !ticket.deadline) {
    return <Pill tone="neutral">No deadline</Pill>;
  }
  if (ticket.deadline_state === "overdue") {
    return <Pill tone="bad">Overdue · {formatDate(ticket.deadline)}</Pill>;
  }
  if (ticket.deadline_state === "due_soon") {
    return <Pill tone="warn">Due · {formatDate(ticket.deadline)}</Pill>;
  }
  if (ticket.deadline_state === "completed") {
    return <Pill tone="good">{formatDate(ticket.deadline)}</Pill>;
  }
  return <Pill tone="info">{formatDate(ticket.deadline)}</Pill>;
}

function TicketDetail({
  ticket,
  configuredOfficials,
  onClose,
}: {
  ticket: TicketRow;
  configuredOfficials: { email: string; label: string }[];
  onClose: () => void;
}) {
  const events = useTicketEvents(ticket.ticket_id);
  const transition = useTransitionTicket();
  const tagMutation = useTagTicket();

  const [notes, setNotes] = useState("");
  const [tagName, setTagName] = useState("");
  const [tagEmail, setTagEmail] = useState("");
  const [tagNote, setTagNote] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function move(status: TicketStatus) {
    setError("");
    setNotice("");
    try {
      const updated = await transition.mutateAsync({
        ticketId: ticket.ticket_id,
        body: { status, notes },
      });
      setNotes("");
      const sent = updated.email_results?.filter((r) => r.status === "sent").length ?? 0;
      setNotice(sent ? `Moved to ${status} · ${sent} notification(s) sent.` : `Moved to ${status}.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Update failed.");
    }
  }

  async function addOfficial(official: TicketOfficial) {
    setError("");
    setNotice("");
    try {
      const updated = await tagMutation.mutateAsync({
        ticketId: ticket.ticket_id,
        officials: [official],
        note: tagNote,
      });
      setTagName("");
      setTagEmail("");
      setTagNote("");
      const sent = updated.email_results?.map((r) => `${r.recipient}: ${r.status}`).join(", ");
      setNotice(sent ? `Tagged ${official.name} (${sent})` : `Tagged ${official.name}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to tag official.");
    }
  }

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-slate-900/40 p-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-auto border border-line bg-white">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <p className="kicker">
              {ticket.ticket_code} · {ticket.from_department} → {ticket.to_department}
            </p>
            <p className="mt-0.5 text-sm font-semibold">{ticket.subject}</p>
            <p className="text-[11px] text-slate-500">
              {ticket.order_no || "No order"} · {ticket.buyer || "—"} · raised by{" "}
              {ticket.created_by || "—"} · {formatDateTime(ticket.created_at)}
            </p>
          </div>
          <button type="button" className="btn-secondary px-2 py-1 text-[11px]" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="space-y-4 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={STATUS_TONE[ticket.status]}>{ticket.status}</Pill>
            <Pill tone={ticket.priority === "Urgent" || ticket.priority === "High" ? "bad" : "neutral"}>
              {ticket.priority}
            </Pill>
            {deadlinePill(ticket)}
            {ticket.department_email ? (
              <span className="font-mono text-[11px] text-slate-500">Dept: {ticket.department_email}</span>
            ) : null}
          </div>

          {ticket.details ? (
            <div className="border border-line bg-slate-50 p-2.5 text-xs text-slate-700 whitespace-pre-wrap">
              {ticket.details}
            </div>
          ) : null}

          <div className="border-t border-line pt-3">
            <p className="label">Tagged higher officials</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {ticket.tagged_officials.length ? (
                ticket.tagged_officials.map((o) => (
                  <Pill key={o.email} tone="info">
                    {o.name} ({o.email})
                  </Pill>
                ))
              ) : (
                <span className="text-[11px] text-slate-400">No officials tagged yet.</span>
              )}
            </div>

            {configuredOfficials.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {configuredOfficials.map((o) => (
                  <button
                    key={o.email}
                    type="button"
                    disabled={tagMutation.isPending}
                    onClick={() => void addOfficial({ name: o.label, email: o.email })}
                    className="border border-line px-2 py-1 text-[11px] text-slate-600 hover:border-amber-500 hover:bg-amber-50"
                  >
                    + Tag {o.label}
                  </button>
                ))}
              </div>
            )}

            <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_1.3fr_1.3fr_auto]">
              <input
                className="field"
                value={tagName}
                onChange={(e) => setTagName(e.target.value)}
                placeholder="Official name"
              />
              <input
                className="field"
                type="email"
                value={tagEmail}
                onChange={(e) => setTagEmail(e.target.value)}
                placeholder="official@company.com"
              />
              <input
                className="field"
                value={tagNote}
                onChange={(e) => setTagNote(e.target.value)}
                placeholder="Note for email (optional)"
              />
              <button
                type="button"
                disabled={tagMutation.isPending || !tagEmail.includes("@")}
                onClick={() =>
                  void addOfficial({
                    name: tagName.trim() || tagEmail.split("@")[0],
                    email: tagEmail.trim(),
                  })
                }
                className="btn-secondary"
              >
                Tag & mail
              </button>
            </div>
          </div>

          <div className="border-t border-line pt-3">
            <p className="label">Update status</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {NEXT_STATUSES[ticket.status].map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={transition.isPending}
                  onClick={() => void move(s)}
                  className="btn-secondary px-2.5 py-1 text-[11px]"
                >
                  {s}
                </button>
              ))}
            </div>
            <textarea
              className="field mt-2"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Resolution / escalation notes..."
            />
          </div>

          {notice ? (
            <p className="border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
              {notice}
            </p>
          ) : null}
          {error ? <ErrorNote error={new Error(error)} /> : null}

          <div className="border-t border-line pt-3">
            <p className="label">Ticket history</p>
            {events.isLoading ? (
              <Loading label="Loading history" />
            ) : (
              <ul className="mt-1 space-y-1">
                {(events.data ?? []).map((ev) => (
                  <li key={ev.event_id} className="flex items-baseline justify-between gap-2 text-[11px]">
                    <span className="text-slate-600">
                      <span className="font-semibold">{ev.event_type}</span> by {ev.actor || "—"}
                      {ev.old_value ? ` · ${ev.old_value} → ${ev.new_value}` : ""}
                      {!ev.old_value && ev.new_value ? ` · ${ev.new_value}` : ""}
                      {ev.details ? ` · ${ev.details}` : ""}
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-slate-400">
                      {formatDateTime(ev.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Tickets() {
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [deadlineFilter, setDeadlineFilter] = useState("");
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [selected, setSelected] = useState<TicketRow | null>(null);

  const meta = useTicketMeta();
  const ticketsQuery = useTickets({
    status: statusFilter || undefined,
    to_department: deptFilter || undefined,
    deadline_state: deadlineFilter || undefined,
    search: search || undefined,
  });
  const createTicket = useCreateTicket();

  const departments = meta.data?.departments ?? ["PPC", "YARN", "YD", "FDFP", "CUT TO PACK"];
  const configuredOfficials = meta.data?.officials ?? [];

  // Form state
  const [fromDept, setFromDept] = useState("PPC");
  const [toDept, setToDept] = useState("FDFP");
  const [deptEmail, setDeptEmail] = useState("");
  const [orderNo, setOrderNo] = useState("");
  const [buyer, setBuyer] = useState("");
  const [priority, setPriority] = useState<TicketPriority>("Normal");
  const [hasDeadline, setHasDeadline] = useState(true);
  const [deadline, setDeadline] = useState("");
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [tagged, setTagged] = useState<TicketOfficial[]>([]);
  const [customName, setCustomName] = useState("");
  const [customEmail, setCustomEmail] = useState("");
  const [formMsg, setFormMsg] = useState("");
  const [formErr, setFormErr] = useState("");

  function toggleConfiguredOfficial(item: { email: string; label: string }) {
    const exists = tagged.some((o) => o.email.toLowerCase() === item.email.toLowerCase());
    if (exists) {
      setTagged(tagged.filter((o) => o.email.toLowerCase() !== item.email.toLowerCase()));
    } else {
      setTagged([...tagged, { name: item.label, email: item.email }]);
    }
  }

  function addCustomOfficial() {
    const email = customEmail.trim();
    if (!email.includes("@")) return;
    if (!tagged.some((o) => o.email.toLowerCase() === email.toLowerCase())) {
      setTagged([...tagged, { name: customName.trim() || email.split("@")[0], email }]);
    }
    setCustomName("");
    setCustomEmail("");
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setFormErr("");
    setFormMsg("");
    try {
      const created = await createTicket.mutateAsync({
        from_department: fromDept,
        to_department: toDept,
        department_email: deptEmail,
        order_no: orderNo,
        buyer,
        priority,
        has_deadline: hasDeadline,
        deadline: hasDeadline ? deadline || null : null,
        subject,
        details,
        tagged_officials: tagged,
      });
      const mailInfo =
        created.email_results?.map((r) => `${r.recipient} (${r.status})`).join(", ") ||
        "no email recipients specified";
      setFormMsg(`Ticket ${created.ticket_code} created · ${mailInfo}.`);
      setSubject("");
      setDetails("");
      setOrderNo("");
      setBuyer("");
      setDeadline("");
      setTagged([]);
      setShowForm(false);
    } catch (cause) {
      setFormErr(cause instanceof Error ? cause.message : "Failed to create ticket.");
    }
  }

  const data = ticketsQuery.data;

  return (
    <>
      <PageHeader
        title="Department support tickets"
        subtitle={
          meta.data?.mail_configured
            ? `Raise cross-department support tickets with optional deadlines & tag higher officials · auto-mail via ${meta.data.sender_email}`
            : "Raise cross-department support tickets with optional deadlines & tag higher officials · set SMTP_PASSWORD / GMAIL_APP_PASSWORD in .env for auto-email"
        }
        actions={
          <button type="button" className="btn-primary" onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Cancel" : "+ New support ticket"}
          </button>
        }
      />

      {formMsg ? (
        <div className="mb-3 border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {formMsg}
        </div>
      ) : null}

      {showForm && (
        <Panel title="Raise department support ticket" className="mb-3">
          <form onSubmit={onSubmit} className="space-y-3">
            <div className="grid gap-2 md:grid-cols-4">
              <label className="block">
                <span className="label">From department</span>
                <select className="field" value={fromDept} onChange={(e) => setFromDept(e.target.value)}>
                  {departments.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="label">Request support from</span>
                <select
                  className="field"
                  value={toDept}
                  onChange={(e) => {
                    const next = e.target.value;
                    setToDept(next);
                    const mapped = meta.data?.department_emails?.[next.toUpperCase()];
                    if (mapped) setDeptEmail(mapped);
                  }}
                >
                  {departments.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="label">Department email (optional)</span>
                <input
                  type="email"
                  className="field"
                  value={deptEmail}
                  onChange={(e) => setDeptEmail(e.target.value)}
                  placeholder="dept@company.com"
                />
              </label>

              <label className="block">
                <span className="label">Priority</span>
                <select
                  className="field"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as TicketPriority)}
                >
                  <option value="Low">Low</option>
                  <option value="Normal">Normal</option>
                  <option value="High">High</option>
                  <option value="Urgent">Urgent</option>
                </select>
              </label>
            </div>

            <div className="grid gap-2 md:grid-cols-4">
              <label className="block">
                <span className="label">Order No (optional)</span>
                <input
                  className="field"
                  value={orderNo}
                  onChange={(e) => setOrderNo(e.target.value)}
                  placeholder="e.g. 11332"
                />
              </label>
              <label className="block">
                <span className="label">Buyer (optional)</span>
                <input
                  className="field"
                  value={buyer}
                  onChange={(e) => setBuyer(e.target.value)}
                  placeholder="e.g. TSCO"
                />
              </label>
              <div className="block">
                <span className="label">Deadline mode</span>
                <div className="flex gap-1.5 pt-0.5">
                  <button
                    type="button"
                    onClick={() => setHasDeadline(true)}
                    className={`flex-1 border px-2 py-1.5 text-[11px] font-semibold ${
                      hasDeadline
                        ? "border-amber-500 bg-amber-50 text-amber-800"
                        : "border-line text-slate-500"
                    }`}
                  >
                    With deadline
                  </button>
                  <button
                    type="button"
                    onClick={() => setHasDeadline(false)}
                    className={`flex-1 border px-2 py-1.5 text-[11px] font-semibold ${
                      !hasDeadline
                        ? "border-sky-500 bg-sky-50 text-sky-800"
                        : "border-line text-slate-500"
                    }`}
                  >
                    No deadline
                  </button>
                </div>
              </div>
              {hasDeadline ? (
                <label className="block">
                  <span className="label">Target deadline date</span>
                  <input
                    type="date"
                    className="field"
                    required={hasDeadline}
                    value={deadline}
                    onChange={(e) => setDeadline(e.target.value)}
                  />
                </label>
              ) : (
                <div className="flex items-end pb-1.5 text-[11px] text-slate-400">
                  Open-ended support ticket (no due date).
                </div>
              )}
            </div>

            <label className="block">
              <span className="label">Subject</span>
              <input
                className="field"
                required
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Short summary of the support needed"
              />
            </label>

            <label className="block">
              <span className="label">Issue details</span>
              <textarea
                className="field"
                rows={3}
                value={details}
                onChange={(e) => setDetails(e.target.value)}
                placeholder="Describe the blocker, quantity, or action needed from the other department"
              />
            </label>

            <div className="border border-line bg-slate-50 p-2.5">
              <p className="label">Tag higher officials (emailed automatically on submit)</p>
              {configuredOfficials.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {configuredOfficials.map((o) => {
                    const active = tagged.some((t) => t.email.toLowerCase() === o.email.toLowerCase());
                    return (
                      <button
                        key={o.email}
                        type="button"
                        onClick={() => toggleConfiguredOfficial(o)}
                        className={`border px-2 py-1 text-[11px] ${
                          active
                            ? "border-amber-600 bg-amber-100 font-semibold text-amber-900"
                            : "border-line bg-white text-slate-600"
                        }`}
                      >
                        {active ? "✓ " : "+ "}
                        {o.label} ({o.email})
                      </button>
                    );
                  })}
                </div>
              )}
              <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_1.4fr_auto]">
                <input
                  className="field"
                  value={customName}
                  onChange={(e) => setCustomName(e.target.value)}
                  placeholder="Official name (e.g. GM Production)"
                />
                <input
                  type="email"
                  className="field"
                  value={customEmail}
                  onChange={(e) => setCustomEmail(e.target.value)}
                  placeholder="official@company.com"
                />
                <button
                  type="button"
                  onClick={addCustomOfficial}
                  disabled={!customEmail.includes("@")}
                  className="btn-secondary"
                >
                  + Tag official
                </button>
              </div>
              {tagged.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {tagged.map((o) => (
                    <span
                      key={o.email}
                      className="inline-flex items-center gap-1 border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] text-amber-900"
                    >
                      {o.name} ({o.email})
                      <button
                        type="button"
                        onClick={() => setTagged(tagged.filter((t) => t.email !== o.email))}
                        className="ml-1 text-amber-700 hover:text-rose-700"
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>

            {formErr ? <ErrorNote error={new Error(formErr)} /> : null}

            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary" onClick={() => setShowForm(false)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary" disabled={createTicket.isPending}>
                {createTicket.isPending ? "Creating & notifying..." : "Create support ticket"}
              </button>
            </div>
          </form>
        </Panel>
      )}

      {ticketsQuery.isLoading ? (
        <Loading label="Loading support tickets" />
      ) : ticketsQuery.error ? (
        <ErrorNote error={ticketsQuery.error} />
      ) : !data?.table_ready ? (
        <EmptyState
          title="Support tickets table not created in Supabase yet"
          hint="Run backend/sql/schema.sql in the Supabase SQL Editor to create support_tickets and support_ticket_events."
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
            <KpiCard label="Open" value={data.kpis.open} tone={data.kpis.open ? "warn" : "default"} />
            <KpiCard label="In progress" value={data.kpis.in_progress} />
            <KpiCard
              label="Escalated"
              value={data.kpis.escalated}
              tone={data.kpis.escalated ? "bad" : "default"}
            />
            <KpiCard
              label="Overdue"
              value={data.kpis.overdue}
              tone={data.kpis.overdue ? "bad" : "default"}
            />
            <KpiCard label="No deadline" value={data.kpis.no_deadline} />
            <KpiCard label="Resolved / Closed" value={data.kpis.resolved} tone="good" />
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2 border border-line bg-white px-3 py-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-line bg-white px-2 py-1.5 text-xs"
            >
              <option value="">All statuses</option>
              <option value="Open">Open</option>
              <option value="In Progress">In Progress</option>
              <option value="Escalated">Escalated</option>
              <option value="Resolved">Resolved</option>
              <option value="Closed">Closed</option>
            </select>

            <select
              value={deptFilter}
              onChange={(e) => setDeptFilter(e.target.value)}
              className="border border-line bg-white px-2 py-1.5 text-xs"
            >
              <option value="">All target departments</option>
              {departments.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>

            <select
              value={deadlineFilter}
              onChange={(e) => setDeadlineFilter(e.target.value)}
              className="border border-line bg-white px-2 py-1.5 text-xs"
            >
              <option value="">All deadlines</option>
              <option value="overdue">Overdue</option>
              <option value="due_soon">Due soon</option>
              <option value="on_track">On track</option>
              <option value="no_deadline">No deadline</option>
            </select>

            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search code, subject, order, buyer..."
              className="min-w-[14rem] flex-1 border border-line px-2.5 py-1.5 text-xs"
            />
          </div>

          <Panel flush title={`Tickets (${data.tickets.length})`} className="mt-3">
            {data.tickets.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No support tickets match the current filters.
              </div>
            ) : (
              <div className="max-h-[62vh] overflow-auto">
                <table className="table-base">
                  <thead className="sticky top-0 bg-slate-50">
                    <tr>
                      <th>Code</th>
                      <th>Route</th>
                      <th>Subject</th>
                      <th>Order / Buyer</th>
                      <th>Priority</th>
                      <th>Status</th>
                      <th>Deadline</th>
                      <th>Tagged officials</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.tickets.map((t) => (
                      <tr
                        key={t.ticket_id}
                        onClick={() => setSelected(t)}
                        className="cursor-pointer hover:bg-slate-50"
                      >
                        <td className="font-mono text-[11px] font-semibold">{t.ticket_code}</td>
                        <td className="text-[11px]">
                          {t.from_department} → <span className="font-semibold">{t.to_department}</span>
                        </td>
                        <td className="max-w-[18rem] truncate font-medium">{t.subject}</td>
                        <td className="text-[11px] text-slate-600">
                          {[t.order_no, t.buyer].filter(Boolean).join(" · ") || "—"}
                        </td>
                        <td>
                          <Pill tone={t.priority === "Urgent" || t.priority === "High" ? "bad" : "neutral"}>
                            {t.priority}
                          </Pill>
                        </td>
                        <td>
                          <Pill tone={STATUS_TONE[t.status]}>{t.status}</Pill>
                        </td>
                        <td>{deadlinePill(t)}</td>
                        <td className="text-[11px] text-slate-600">
                          {t.tagged_officials.length
                            ? t.tagged_officials.map((o) => o.name).join(", ")
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}

      {selected && (
        <TicketDetail
          ticket={
            data?.tickets.find((t) => t.ticket_id === selected.ticket_id) ?? selected
          }
          configuredOfficials={configuredOfficials}
          onClose={() => setSelected(null)}
        />
      )}
    </>
  );
}
