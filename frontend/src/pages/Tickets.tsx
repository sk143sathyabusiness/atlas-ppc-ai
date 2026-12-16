import { lazy, Suspense, useDeferredValue, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  useCreateQuery,
  useCreateTicket,
  useMailHealth,
  useQueries,
  useQueryEvents,
  useTagTicket,
  useTicketEvents,
  useTicketMeta,
  useTickets,
  useTransitionQuery,
  useTransitionTicket,
} from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import {
  AlertBanner,
  EmptyState,
  ErrorNote,
  KpiCard,
  Loading,
  PageHeader,
  Panel,
  Pill,
  RefreshButton,
} from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import {
  forecastNextWeek,
  PORTAL_OPEN_QUERY_CAP,
  queryPrediction,
  ticketPrediction,
  worstPortalOrder,
} from "../lib/insights";
import type {
  QueryRow,
  QuerySeverity,
  QueryStatus,
  TicketOfficial,
  TicketPriority,
  TicketRow,
  TicketStatus,
} from "../lib/types";

const TicketStatusDonut = lazy(() =>
  import("./TicketCharts").then((mod) => ({ default: mod.TicketStatusDonut })),
);
const TicketsByDepartmentBar = lazy(() =>
  import("./TicketCharts").then((mod) => ({ default: mod.TicketsByDepartmentBar })),
);

function ChartFallback() {
  return <div className="h-56 animate-pulse rounded-panel bg-[#f2faf7]" aria-hidden />;
}

const TICKET_TONE: Record<TicketStatus, "neutral" | "warn" | "bad" | "good" | "info"> = {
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

const QUERY_TONE: Record<QueryStatus, "neutral" | "warn" | "bad" | "good" | "info"> = {
  Open: "warn",
  Acknowledged: "info",
  Escalated: "bad",
  Resolved: "good",
  Closed: "neutral",
};

const NEXT_QUERY_STATUS: Record<QueryStatus, QueryStatus[]> = {
  Open: ["Acknowledged", "Escalated", "Resolved", "Closed"],
  Acknowledged: ["Escalated", "Resolved", "Closed"],
  Escalated: ["Resolved", "Closed", "Acknowledged"],
  Resolved: ["Closed", "Acknowledged"],
  Closed: [],
};

const QUERY_FILTERS: (QueryStatus | "")[] = ["", "Open", "Acknowledged", "Escalated", "Resolved", "Closed"];

const FILTER_CONTROL =
  "h-9 rounded-lg border border-line bg-paper px-2.5 text-[12px] text-slate-700 outline-none transition-colors duration-200 focus:border-accent";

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

function Modal({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-[#16302b]/45 p-4">
      <div
        className="flex max-h-[90dvh] w-full max-w-2xl flex-col overflow-hidden rounded-panel border border-line bg-paper shadow-drawer"
        role="dialog"
        aria-modal="true"
      >
        {children}
      </div>
      <button type="button" aria-label="Close" className="absolute inset-0 -z-10" onClick={onClose} />
    </div>
  );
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
      const sending = updated.email_results?.filter((r) => r.status === "sending").length ?? 0;
      setNotice(
        sent
          ? `Moved to ${status} · ${sent} notification(s) sent.`
          : sending
            ? `Moved to ${status} · notification is sending now.`
            : `Moved to ${status}.`,
      );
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

  const canTag = tagEmail.includes("@");

  return (
    <Modal onClose={onClose}>
      <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <p className="kicker">
            {ticket.ticket_code} · {ticket.from_department} → {ticket.to_department}
          </p>
          <p className="mt-1 text-[16px] font-semibold leading-snug tracking-[-0.01em]">
            {ticket.subject}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            {ticket.order_no || "No order"} · {ticket.buyer || "—"} · raised by{" "}
            {ticket.created_by || "—"} · {formatDateTime(ticket.created_at)}
          </p>
        </div>
        <button type="button" className="btn-secondary shrink-0 px-2.5 py-1 text-[11px]" onClick={onClose}>
          Close
        </button>
      </div>

      <div className="space-y-4 overflow-y-auto px-5 py-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <Pill tone={TICKET_TONE[ticket.status]}>{ticket.status}</Pill>
          <Pill tone={ticket.priority === "Urgent" || ticket.priority === "High" ? "bad" : "neutral"}>
            {ticket.priority}
          </Pill>
          {deadlinePill(ticket)}
          {ticketPrediction(ticket) ? (
            <Pill tone={ticketPrediction(ticket)!.tone}>{ticketPrediction(ticket)!.label}</Pill>
          ) : null}
          {ticket.assigned_to ? <Pill tone="info">Assigned · {ticket.assigned_to}</Pill> : null}
          {ticket.department_email ? (
            <span className="font-mono text-[10.5px] text-slate-500">{ticket.department_email}</span>
          ) : null}
        </div>

        {ticket.details ? (
          <div className="whitespace-pre-wrap rounded-lg border border-line bg-[#f3fbf8] px-3 py-2.5 text-[12.5px] leading-relaxed text-slate-700">
            {ticket.details}
          </div>
        ) : null}

        <div className="border-t border-line pt-3">
          <p className="label">Tagged higher officials</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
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

          {configuredOfficials.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {configuredOfficials.map((o) => (
                <button
                  key={o.email}
                  type="button"
                  disabled={tagMutation.isPending}
                  onClick={() => void addOfficial({ name: o.label, email: o.email })}
                  className="chip transition-colors duration-200 hover:border-[#a7d8cf] hover:text-ink"
                >
                  + {o.label}
                </button>
              ))}
            </div>
          ) : null}

          <div className="mt-2 grid gap-1.5 sm:grid-cols-[1fr_1.2fr_1.2fr_auto]">
            <input
              className="field"
              value={tagName}
              onChange={(event) => setTagName(event.target.value)}
              placeholder="Official name"
            />
            <input
              className="field"
              type="email"
              value={tagEmail}
              onChange={(event) => setTagEmail(event.target.value)}
              placeholder="official@company.com"
            />
            <input
              className="field"
              value={tagNote}
              onChange={(event) => setTagNote(event.target.value)}
              placeholder="Note for email (optional)"
            />
            <button
              type="button"
              disabled={tagMutation.isPending || !canTag}
              onClick={() =>
                void addOfficial({
                  name: tagName.trim() || tagEmail.split("@")[0],
                  email: tagEmail.trim(),
                })
              }
              className="btn-secondary whitespace-nowrap"
            >
              Tag & mail
            </button>
          </div>
        </div>

        <div className="border-t border-line pt-3">
          <p className="label">Update status</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {NEXT_STATUSES[ticket.status].map((status) => (
              <button
                key={status}
                type="button"
                disabled={transition.isPending}
                onClick={() => void move(status)}
                className="btn-secondary px-2.5 py-1 text-[11px]"
              >
                {status}
              </button>
            ))}
          </div>
          <textarea
            className="field mt-2"
            rows={2}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="Resolution / escalation notes..."
          />
        </div>

        {notice ? (
          <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11.5px] text-emerald-800">
            {notice}
          </p>
        ) : null}
        {error ? <ErrorNote error={new Error(error)} /> : null}

        <div className="border-t border-line pt-3">
          <p className="label">Ticket history</p>
          {events.isLoading ? (
            <Loading label="Loading history" />
          ) : (
            <ul className="mt-1.5 space-y-1.5">
              {(events.data ?? []).map((event) => (
                <li key={event.event_id} className="flex items-baseline justify-between gap-3 text-[11px]">
                  <span className="text-slate-600">
                    <span className="font-semibold text-ink">{event.event_type}</span> by{" "}
                    {event.actor || "—"}
                    {event.old_value ? ` · ${event.old_value} → ${event.new_value}` : ""}
                    {!event.old_value && event.new_value ? ` · ${event.new_value}` : ""}
                    {event.details ? ` · ${event.details}` : ""}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-slate-400">
                    {formatDateTime(event.created_at)}
                  </span>
                </li>
              ))}
              {(events.data ?? []).length === 0 ? (
                <li className="text-[11px] text-slate-400">No events recorded yet.</li>
              ) : null}
            </ul>
          )}
        </div>
      </div>
    </Modal>
  );
}

function QueryDetail({ query, onClose }: { query: QueryRow; onClose: () => void }) {
  const events = useQueryEvents(query.query_id);
  const transition = useTransitionQuery();
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");

  async function move(status: QueryStatus) {
    setError("");
    try {
      await transition.mutateAsync({ queryId: query.query_id, status, notes });
      setNotes("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Transition failed.");
    }
  }

  return (
    <Modal onClose={onClose}>
      <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <p className="kicker">
            Buyer query · via {query.raised_via} · {formatDateTime(query.created_at)}
          </p>
          <p className="mt-1 text-[16px] font-semibold leading-snug tracking-[-0.01em]">
            {query.subject}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            {query.order_no || "No order"} · {query.buyer || "—"} · raised by {query.raised_by || "—"}
          </p>
        </div>
        <button type="button" className="btn-secondary shrink-0 px-2.5 py-1 text-[11px]" onClick={onClose}>
          Close
        </button>
      </div>

      <div className="space-y-4 overflow-y-auto px-5 py-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <Pill tone={QUERY_TONE[query.status]}>{query.status}</Pill>
          <Pill tone={query.severity === "Critical" || query.severity === "High" ? "bad" : "neutral"}>
            {query.severity}
          </Pill>
          {queryPrediction(query) ? (
            <Pill tone={queryPrediction(query)!.tone}>{queryPrediction(query)!.label}</Pill>
          ) : null}
          <span className="font-mono text-[10.5px] text-slate-500">
            level {query.escalation_level} · {query.assigned_to || "unassigned"}
          </span>
        </div>

        {query.details ? (
          <div className="whitespace-pre-wrap rounded-lg border border-line bg-[#f3fbf8] px-3 py-2.5 text-[12.5px] leading-relaxed text-slate-700">
            {query.details}
          </div>
        ) : null}

        <div>
          <p className="label">Move to</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {NEXT_QUERY_STATUS[query.status].map((status) => (
              <button
                key={status}
                type="button"
                className="btn-secondary px-2.5 py-1 text-[11px]"
                disabled={transition.isPending}
                onClick={() => void move(status)}
              >
                {status}
              </button>
            ))}
            {NEXT_QUERY_STATUS[query.status].length === 0 ? (
              <span className="text-[11px] text-slate-400">No further transitions.</span>
            ) : null}
          </div>
          <textarea
            className="field mt-2"
            rows={2}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="What happened / what was told to the buyer"
          />
        </div>

        {error ? <ErrorNote error={new Error(error)} /> : null}

        <div className="border-t border-line pt-3">
          <p className="label">History</p>
          {events.isLoading ? (
            <Loading label="Loading events" />
          ) : (
            <ul className="mt-1.5 space-y-1.5">
              {(events.data ?? []).map((event) => (
                <li key={event.event_id} className="flex items-baseline justify-between gap-3 text-[11px]">
                  <span className="text-slate-600">
                    <span className="font-semibold text-ink">{event.event_type}</span> by{" "}
                    {event.actor || "—"}
                    {event.old_value ? ` · ${event.old_value} → ${event.new_value}` : ""}
                    {event.details ? ` · ${event.details}` : ""}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-slate-400">
                    {formatDateTime(event.created_at)}
                  </span>
                </li>
              ))}
              {(events.data ?? []).length === 0 ? (
                <li className="text-[11px] text-slate-400">No events recorded yet.</li>
              ) : null}
            </ul>
          )}
        </div>
      </div>
    </Modal>
  );
}

/** Department support tickets — the main desk of this workspace. */
function TicketDesk() {
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [deadlineFilter, setDeadlineFilter] = useState("");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [showForm, setShowForm] = useState(false);
  const [selected, setSelected] = useState<TicketRow | null>(null);
  const ticketLocation = useLocation();
  const ticketParam = new URLSearchParams(ticketLocation.search).get("ticket");
  const ticketParamHandled = useRef<string | null>(null);

  const meta = useTicketMeta();
  const ticketsQuery = useTickets({
    status: statusFilter || undefined,
    to_department: deptFilter || undefined,
    deadline_state: deadlineFilter || undefined,
    search: deferredSearch || undefined,
  });
  const createTicket = useCreateTicket();

  const departments = meta.data?.departments ?? ["PPC", "YARN", "YD", "FDFP", "CUT TO PACK"];
  const configuredOfficials = meta.data?.officials ?? [];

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

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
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
      setFormMsg(`Ticket ${created.ticket_code} created · mail sending now to ${mailInfo}.`);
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

  // Deep link from the header bell: /support?ticket=<id> opens that ticket.
  useEffect(() => {
    if (!ticketParam || !data?.tickets || ticketParamHandled.current === ticketParam) return;
    const found = data.tickets.find((row) => row.ticket_id === ticketParam);
    if (found) {
      ticketParamHandled.current = ticketParam;
      setSelected(found);
    }
  }, [ticketParam, data]);

  const highestIssue = useMemo(() => {
    const open = (data?.tickets ?? []).filter((ticket) => ticket.is_open && ticket.deadline);
    const overdue = open
      .filter((ticket) => ticket.deadline_state === "overdue")
      .sort((a, b) => String(a.deadline).localeCompare(String(b.deadline)));
    if (overdue.length) return { ticket: overdue[0], kind: "overdue" as const, count: overdue.length };
    const dueSoon = open
      .filter((ticket) => ticket.deadline_state === "due_soon")
      .sort((a, b) => String(a.deadline).localeCompare(String(b.deadline)));
    if (dueSoon.length) return { ticket: dueSoon[0], kind: "due_soon" as const, count: dueSoon.length };
    return null;
  }, [data]);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-[70ch] text-[12px] leading-relaxed text-slate-500">
          {meta.data?.mail_configured
            ? `Cross-department support desk · notifications mail from ${meta.data.sender_email}`
            : "Cross-department support desk · set SMTP_PASSWORD / GMAIL_APP_PASSWORD on the API for auto-email"}
        </p>
        <div className="flex items-center gap-2">
          <button type="button" className="btn-primary" onClick={() => setShowForm((value) => !value)}>
            {showForm ? "Cancel" : "+ New support ticket"}
          </button>
          <RefreshButton onRefresh={() => void ticketsQuery.refetch()} />
        </div>
      </div>

      {formMsg ? (
        <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11.5px] text-emerald-800">
          {formMsg}
        </p>
      ) : null}

      {showForm ? (
        <Panel className="mt-3" title="Raise department support ticket" subtitle="Optional deadline · tag higher officials · mail on submit">
          <form onSubmit={onSubmit} className="space-y-3">
            <div className="grid gap-2 md:grid-cols-4">
              <label className="block">
                <span className="label">From department</span>
                <select className="field" value={fromDept} onChange={(event) => setFromDept(event.target.value)}>
                  {departments.map((dept) => (
                    <option key={dept} value={dept}>
                      {dept}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="label">Request support from</span>
                <select
                  className="field"
                  value={toDept}
                  onChange={(event) => {
                    const next = event.target.value;
                    setToDept(next);
                    const mapped = meta.data?.department_emails?.[next.toUpperCase()];
                    if (mapped) setDeptEmail(mapped);
                  }}
                >
                  {departments.map((dept) => (
                    <option key={dept} value={dept}>
                      {dept}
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
                  onChange={(event) => setDeptEmail(event.target.value)}
                  placeholder="dept@company.com"
                />
              </label>

              <label className="block">
                <span className="label">Priority</span>
                <select
                  className="field"
                  value={priority}
                  onChange={(event) => setPriority(event.target.value as TicketPriority)}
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
                  className="field font-mono"
                  value={orderNo}
                  onChange={(event) => setOrderNo(event.target.value)}
                  placeholder="e.g. 11332"
                />
              </label>
              <label className="block">
                <span className="label">Buyer (optional)</span>
                <input
                  className="field"
                  value={buyer}
                  onChange={(event) => setBuyer(event.target.value)}
                  placeholder="e.g. TSCO"
                />
              </label>
              <div>
                <span className="label">Deadline mode</span>
                <div className="mt-1 flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => setHasDeadline(true)}
                    className={`flex-1 rounded-lg border px-2 py-1.5 text-[11px] font-semibold transition-colors duration-200 ${
                      hasDeadline
                        ? "border-accent/40 bg-accent/10 text-[#0b6f5e]"
                        : "border-line bg-paper text-slate-500 hover:border-[#a7d8cf]"
                    }`}
                  >
                    With deadline
                  </button>
                  <button
                    type="button"
                    onClick={() => setHasDeadline(false)}
                    className={`flex-1 rounded-lg border px-2 py-1.5 text-[11px] font-semibold transition-colors duration-200 ${
                      !hasDeadline
                        ? "border-slate-400 bg-[#ecf6f2] text-slate-700"
                        : "border-line bg-paper text-slate-500 hover:border-[#a7d8cf]"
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
                    onChange={(event) => setDeadline(event.target.value)}
                  />
                </label>
              ) : (
                <p className="flex items-end pb-2 text-[11px] leading-relaxed text-slate-400">
                  Open-ended request without a due date.
                </p>
              )}
            </div>

            <label className="block">
              <span className="label">Subject</span>
              <input
                className="field"
                required
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                placeholder="Short summary of the support needed"
              />
            </label>

            <label className="block">
              <span className="label">Issue details</span>
              <textarea
                className="field"
                rows={3}
                value={details}
                onChange={(event) => setDetails(event.target.value)}
                placeholder="Describe the blocker, quantity, or action needed from the other department"
              />
            </label>

            <div className="rounded-lg border border-line bg-[#f3fbf8] p-3">
              <p className="label">Tag higher officials (emailed automatically on submit)</p>
              {configuredOfficials.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {configuredOfficials.map((official) => {
                    const active = tagged.some(
                      (item) => item.email.toLowerCase() === official.email.toLowerCase(),
                    );
                    return (
                      <button
                        key={official.email}
                        type="button"
                        onClick={() => toggleConfiguredOfficial(official)}
                        className={`chip transition-colors duration-200 ${
                          active
                            ? "border-accent/40 bg-accent/10 font-semibold text-[#0b6f5e]"
                            : "hover:border-[#a7d8cf] hover:text-ink"
                        }`}
                      >
                        {active ? "✓ " : "+ "}
                        {official.label} ({official.email})
                      </button>
                    );
                  })}
                </div>
              ) : null}
              <div className="mt-2 grid gap-1.5 sm:grid-cols-[1fr_1.4fr_auto]">
                <input
                  className="field"
                  value={customName}
                  onChange={(event) => setCustomName(event.target.value)}
                  placeholder="Official name (e.g. GM Production)"
                />
                <input
                  type="email"
                  className="field"
                  value={customEmail}
                  onChange={(event) => setCustomEmail(event.target.value)}
                  placeholder="official@company.com"
                />
                <button
                  type="button"
                  onClick={addCustomOfficial}
                  disabled={!customEmail.includes("@")}
                  className="btn-secondary whitespace-nowrap"
                >
                  + Tag official
                </button>
              </div>
              {tagged.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {tagged.map((official) => (
                    <span
                      key={official.email}
                      className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/[0.08] px-2 py-0.5 text-[10.5px] text-[#0b6f5e]"
                    >
                      {official.name} ({official.email})
                      <button
                        type="button"
                        onClick={() => setTagged(tagged.filter((item) => item.email !== official.email))}
                        className="ml-0.5 text-[#0f8a74] hover:text-rose-700"
                        aria-label={`Remove ${official.email}`}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              ) : null}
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
      ) : null}

      {ticketsQuery.isLoading ? (
        <div className="mt-4">
          <Loading label="Loading support tickets" />
        </div>
      ) : ticketsQuery.error ? (
        <div className="mt-4">
          <ErrorNote error={ticketsQuery.error} />
        </div>
      ) : !data?.table_ready ? (
        <div className="mt-4">
          <EmptyState
            title="Support tickets table not created in Supabase yet"
            hint="Run backend/sql/schema.sql in the Supabase SQL Editor to create support_tickets and support_ticket_events."
          />
        </div>
      ) : (
        <>
          <div className="mt-4 grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
            <KpiCard label="Open" value={data.kpis.open} tone={data.kpis.open ? "warn" : "default"} />
            <KpiCard label="In progress" value={data.kpis.in_progress} />
            <KpiCard
              label="Escalated"
              value={data.kpis.escalated}
              tone={data.kpis.escalated ? "bad" : "default"}
            />
            <KpiCard label="Overdue" value={data.kpis.overdue} tone={data.kpis.overdue ? "bad" : "default"} />
            <KpiCard label="No deadline" value={data.kpis.no_deadline} />
            <KpiCard label="Resolved / closed" value={data.kpis.resolved} tone="good" />
          </div>

          {highestIssue ? (
            <div className="mt-3">
              <AlertBanner
                tone={highestIssue.kind === "overdue" ? "bad" : "warn"}
                title={
                  highestIssue.kind === "overdue"
                    ? `Highest issue · most overdue ${highestIssue.ticket.ticket_code} (${highestIssue.count} overdue)`
                    : `Highest issue · next due ${highestIssue.ticket.ticket_code} (${highestIssue.count} due soon)`
                }
              >
                {highestIssue.ticket.subject} · {highestIssue.ticket.from_department} →{" "}
                {highestIssue.ticket.to_department} · deadline {formatDate(highestIssue.ticket.deadline)} ·{" "}
                {highestIssue.ticket.priority}
              </AlertBanner>
            </div>
          ) : null}

          <div className="mt-3 grid gap-3 xl:grid-cols-2">
            <Panel title="Ticket status mix" subtitle="Loaded tickets · open work first">
              <Suspense fallback={<ChartFallback />}>
                <TicketStatusDonut tickets={data.tickets} />
              </Suspense>
            </Panel>
            <Panel title="Tickets by target department" subtitle="Open (dark) + overdue (red), stacked">
              <Suspense fallback={<ChartFallback />}>
                <TicketsByDepartmentBar tickets={data.tickets} />
              </Suspense>
            </Panel>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-panel border border-line bg-paper px-3 py-2.5 shadow-card">
            <select
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              className={FILTER_CONTROL}
              aria-label="Filter by status"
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
              onChange={(event) => setDeptFilter(event.target.value)}
              className={FILTER_CONTROL}
              aria-label="Filter by target department"
            >
              <option value="">All target departments</option>
              {departments.map((dept) => (
                <option key={dept} value={dept}>
                  {dept}
                </option>
              ))}
            </select>

            <select
              value={deadlineFilter}
              onChange={(event) => setDeadlineFilter(event.target.value)}
              className={FILTER_CONTROL}
              aria-label="Filter by deadline"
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
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search code, subject, order, buyer..."
              className="h-9 min-w-[13rem] flex-1 rounded-lg border border-line bg-paper px-2.5 text-[12px] text-slate-700 outline-none transition-colors duration-200 placeholder:text-slate-400 focus:border-accent"
            />
          </div>

          <Panel
            flush
            className="mt-3"
            title={`Tickets (${data.tickets.length})`}
            subtitle="Newest first"
          >
            {data.tickets.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No support tickets match these filters"
                  hint="Clear a filter, or raise a new ticket above."
                />
              </div>
            ) : (
              <div className="max-h-[62vh] overflow-auto">
                <table className="table-base">
                  <thead className="sticky top-0 bg-[#f7fcfa]">
                    <tr>
                      <th>Code</th>
                      <th>Route</th>
                      <th>Subject</th>
                      <th>Order / buyer</th>
                      <th>Priority</th>
                      <th>Status</th>
                      <th>Deadline</th>
                      <th>Tagged officials</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.tickets.map((ticket) => (
                      <tr
                        key={ticket.ticket_id}
                        onClick={() => setSelected(ticket)}
                        className={`cursor-pointer transition-colors duration-150 hover:bg-[#f2faf7] ${
                          ticket.deadline_state === "overdue"
                            ? "bg-rose-50/70"
                            : ticket.deadline_state === "due_soon"
                              ? "bg-amber-50/70"
                              : ticket.deadline_state === "completed"
                                ? "bg-emerald-50/50"
                                : ""
                        }`}
                      >
                        <td className="whitespace-nowrap font-mono text-[11px] font-semibold">
                          {ticket.ticket_code}
                        </td>
                        <td className="whitespace-nowrap text-[11px]">
                          {ticket.from_department} →{" "}
                          <span className="font-semibold">{ticket.to_department}</span>
                        </td>
                        <td className="max-w-[18rem] truncate font-medium">{ticket.subject}</td>
                        <td className="whitespace-nowrap text-[11px] text-slate-600">
                          {[ticket.order_no, ticket.buyer].filter(Boolean).join(" · ") || "—"}
                        </td>
                        <td>
                          <Pill
                            tone={
                              ticket.priority === "Urgent" || ticket.priority === "High" ? "bad" : "neutral"
                            }
                          >
                            {ticket.priority}
                          </Pill>
                        </td>
                        <td>
                          <Pill tone={TICKET_TONE[ticket.status]}>{ticket.status}</Pill>
                        </td>
                        <td className="whitespace-nowrap">
                          {deadlinePill(ticket)}
                          {ticketPrediction(ticket) ? (
                            <p className="mt-1">
                              <Pill tone={ticketPrediction(ticket)!.tone}>
                                {ticketPrediction(ticket)!.label}
                              </Pill>
                            </p>
                          ) : null}
                        </td>
                        <td className="max-w-[12rem] truncate text-[11px] text-slate-600">
                          {ticket.tagged_officials.length
                            ? ticket.tagged_officials.map((official) => official.name).join(", ")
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

      {selected ? (
        <TicketDetail
          ticket={data?.tickets.find((row) => row.ticket_id === selected.ticket_id) ?? selected}
          configuredOfficials={configuredOfficials}
          onClose={() => setSelected(null)}
        />
      ) : null}
    </>
  );
}

/** Buyer + internal queries — the raised-from-outside half of the same desk. */
function QueryDesk() {
  const { actor } = useAuth();
  const [status, setStatus] = useState<QueryStatus | "">("");
  const list = useQueries(status ? { status } : {});
  const create = useCreateQuery();
  const [selected, setSelected] = useState<QueryRow | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [orderNo, setOrderNo] = useState("");
  const [buyer, setBuyer] = useState("");
  const [severity, setSeverity] = useState<QuerySeverity>("Normal");
  const [error, setError] = useState("");

  const rows = list.data ?? [];
  const counts = {
    open: rows.filter((row) => row.status === "Open").length,
    escalated: rows.filter((row) => row.status === "Escalated").length,
    resolved: rows.filter((row) => row.status === "Resolved").length,
    criticalHighOpen: rows.filter(
      (row) =>
        (row.severity === "Critical" || row.severity === "High") &&
        row.status !== "Resolved" &&
        row.status !== "Closed",
    ).length,
  };
  const forecast = forecastNextWeek(rows);
  const capWorst = worstPortalOrder(rows);
  const likelyMissed = rows.filter((row) => queryPrediction(row)?.tone === "bad").length;

  async function raise() {
    setError("");
    try {
      await create.mutateAsync({ order_no: orderNo, buyer, subject, details, severity });
      setSubject("");
      setDetails("");
      setOrderNo("");
      setBuyer("");
      setShowForm(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not raise the query.");
    }
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-[70ch] text-[12px] leading-relaxed text-slate-500">
          Queries raised from the buyer portal and by staff. Acknowledge, escalate to officials,
          resolve, then close.
        </p>
        <div className="flex items-center gap-2">
          <button type="button" className="btn-primary" onClick={() => setShowForm((value) => !value)}>
            {showForm ? "Cancel" : "+ Raise query"}
          </button>
          <RefreshButton onRefresh={() => void list.refetch()} />
        </div>
      </div>

      {showForm ? (
        <Panel className="mt-3" title="Raise a query" subtitle="Notifies the first official by email">
          <div className="grid gap-2 lg:grid-cols-[160px_160px_minmax(200px,1fr)_120px]">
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
              <span className="label">Buyer</span>
              <input
                className="field"
                value={buyer}
                onChange={(event) => setBuyer(event.target.value)}
                placeholder="Buyer name"
              />
            </label>
            <label className="block">
              <span className="label">Subject</span>
              <input
                className="field"
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                placeholder="What is the query about"
              />
            </label>
            <label className="block">
              <span className="label">Severity</span>
              <select
                className="field"
                value={severity}
                onChange={(event) => setSeverity(event.target.value as QuerySeverity)}
              >
                {(["Low", "Normal", "High", "Critical"] as const).map((level) => (
                  <option key={level}>{level}</option>
                ))}
              </select>
            </label>
          </div>
          <label className="mt-2 block">
            <span className="label">Details</span>
            <textarea
              className="field"
              rows={2}
              value={details}
              onChange={(event) => setDetails(event.target.value)}
              placeholder="Full context for the officials"
            />
          </label>
          {error ? (
            <div className="mt-2">
              <ErrorNote error={new Error(error)} />
            </div>
          ) : null}
          <div className="mt-3 flex items-center justify-between gap-2">
            <p className="font-mono text-[10px] text-slate-400">raised by {actor}</p>
            <button
              type="button"
              className="btn-primary"
              disabled={create.isPending || !subject.trim()}
              onClick={() => void raise()}
            >
              {create.isPending ? "Saving..." : "Raise query"}
            </button>
          </div>
        </Panel>
      ) : null}

      <div className="mt-4 grid grid-cols-2 gap-2.5 lg:grid-cols-5">
        <KpiCard label="Open" value={counts.open} tone={counts.open ? "warn" : "default"} />
        <KpiCard
          label="Critical / High open"
          value={counts.criticalHighOpen}
          hint={likelyMissed ? `${likelyMissed} likely missed SLA` : "severity needs eyes"}
          tone={counts.criticalHighOpen ? "bad" : "default"}
        />
        <KpiCard label="Escalated" value={counts.escalated} tone={counts.escalated ? "bad" : "default"} />
        <KpiCard label="Resolved" value={counts.resolved} tone="good" />
        <KpiCard
          label="All queries"
          value={rows.length}
          hint={`Forecast next week ≈ ${forecast} (trailing 7 days)`}
        />
      </div>

      {capWorst ? (
        <div className="mt-3">
          <AlertBanner tone="warn" title={`Portal query cap warning · order ${capWorst.order}`}>
            {capWorst.count} open queries is at least 80% of the {PORTAL_OPEN_QUERY_CAP}-query portal cap for
            this order. Resolve some before more buyer queries can be raised.
          </AlertBanner>
        </div>
      ) : null}

      {likelyMissed ? (
        <div className="mt-3">
          <AlertBanner tone="bad" title={`${likelyMissed} quer${likelyMissed === 1 ? "y" : "ies"} likely to miss SLA`}>
            Open for 2+ days with no acknowledgement. Acknowledge or escalate from the inbox below.
          </AlertBanner>
        </div>
      ) : null}

      <Panel
        flush
        className="mt-3"
        title="Query inbox"
        subtitle={list.data ? `${rows.length} shown` : "loading"}
        actions={
          <div className="flex flex-wrap gap-1">
            {QUERY_FILTERS.map((value) => (
              <button
                key={value || "all"}
                type="button"
                className={`rounded-full border px-2.5 py-0.5 text-[10.5px] font-semibold transition-colors duration-200 ${
                  status === value
                    ? "border-ink bg-ink text-white"
                    : "border-line bg-paper text-slate-600 hover:border-[#a7d8cf]"
                }`}
                onClick={() => setStatus(value)}
              >
                {value || "All"}
              </button>
            ))}
          </div>
        }
      >
        {list.isLoading ? (
          <div className="p-3">
            <Loading label="Loading queries" />
          </div>
        ) : list.error ? (
          <div className="p-3">
            <ErrorNote error={list.error} />
          </div>
        ) : rows.length === 0 ? (
          <div className="p-3">
            <EmptyState title="No queries in this view" hint="Raise one above, or wait for a buyer portal query." />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Subject</th>
                  <th>Order / buyer</th>
                  <th>Severity</th>
                  <th>Status</th>
                  <th>Level</th>
                  <th>Raised</th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.query_id}>
                    <td className="max-w-[320px]">
                      <p className="font-medium text-slate-800">{row.subject}</p>
                      <p className="text-[11px] text-slate-500">
                        via {row.raised_via} · {row.raised_by}
                      </p>
                    </td>
                    <td>
                      <p className="font-mono text-[11px] font-semibold">{row.order_no || "-"}</p>
                      <p className="text-[11px] text-slate-500">{row.buyer || "-"}</p>
                    </td>
                    <td>
                      <Pill tone={row.severity === "Critical" || row.severity === "High" ? "bad" : "neutral"}>
                        {row.severity}
                      </Pill>
                    </td>
                    <td>
                      <Pill tone={QUERY_TONE[row.status]}>{row.status}</Pill>
                      {queryPrediction(row) ? (
                        <p className="mt-1">
                          <Pill tone={queryPrediction(row)!.tone}>{queryPrediction(row)!.label}</Pill>
                        </p>
                      ) : null}
                    </td>
                    <td className="num">{row.escalation_level}</td>
                    <td className="whitespace-nowrap text-[11px] text-slate-500">
                      {formatDateTime(row.created_at)}
                    </td>
                    <td className="text-right">
                      <button
                        type="button"
                        className="btn-secondary px-2 py-0.5 text-[11px]"
                        onClick={() => setSelected(row)}
                      >
                        Open
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {selected ? (
        <QueryDetail
          query={rows.find((row) => row.query_id === selected.query_id) ?? selected}
          onClose={() => setSelected(null)}
        />
      ) : null}
    </>
  );
}

export default function Support() {
  const location = useLocation();
  const navigate = useNavigate();
  const tab = location.pathname.startsWith("/support/queries") ? "queries" : "tickets";

  const meta = useTicketMeta();
  const mailHealth = useMailHealth();
  const queries = useQueries();
  const tickets = useTickets();
  const openQueries = (queries.data ?? []).filter(
    (row) => row.status !== "Closed" && row.status !== "Resolved",
  ).length;

  return (
    <>
      <PageHeader
        eyebrow="One support desk"
        title="Support"
        subtitle="Department tickets and buyer queries in one place — same owners, same history, same mail trail."
        step="support"
        source="ticket + query log · one history per thread"
      />

      {mailHealth.data && !mailHealth.data.smtp_configured ? (
        <div className="mb-4">
          <AlertBanner tone="warn" title="Outbound mail not configured">
            Ticket and query emails will be logged as skipped until the Gmail client id, secret and refresh token are set on the API.
          </AlertBanner>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 border-b border-line">
        <button
          type="button"
          onClick={() => navigate("/support")}
          className={`-mb-px border-b-2 px-1 pb-2.5 pt-1 text-[12.5px] font-semibold transition-colors duration-200 ${
            tab === "tickets"
              ? "border-accent text-ink"
              : "border-transparent text-slate-500 hover:text-ink"
          }`}
        >
          Department tickets
          {meta.data ? (
            <span className="ml-1.5 font-mono text-[10px] text-slate-400">
              {tickets.data?.kpis.open ?? 0} open
            </span>
          ) : null}
        </button>
        <button
          type="button"
          onClick={() => navigate("/support/queries")}
          className={`-mb-px border-b-2 px-1 pb-2.5 pt-1 text-[12.5px] font-semibold transition-colors duration-200 ${
            tab === "queries"
              ? "border-accent text-ink"
              : "border-transparent text-slate-500 hover:text-ink"
          }`}
        >
          Buyer queries
          {queries.data ? (
            <span className="ml-1.5 font-mono text-[10px] text-slate-400">{openQueries} open</span>
          ) : null}
        </button>
      </div>

      <div className="mt-4">{tab === "queries" ? <QueryDesk /> : <TicketDesk />}</div>
    </>
  );
}
