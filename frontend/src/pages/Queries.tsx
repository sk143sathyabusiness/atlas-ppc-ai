import { useState } from "react";

import { useCreateQuery, useQueries, useQueryEvents, useTransitionQuery } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { EmptyState, ErrorNote, KpiCard, Loading, PageHeader, Panel, Pill } from "../components/ui";
import { formatDateTime } from "../lib/format";
import type { QuerySeverity, QueryRow, QueryStatus } from "../lib/types";

const STATUS_TONE: Record<QueryStatus, "neutral" | "warn" | "bad" | "good" | "info"> = {
  Open: "warn",
  Acknowledged: "info",
  Escalated: "bad",
  Resolved: "good",
  Closed: "neutral",
};

const NEXT: Record<QueryStatus, QueryStatus[]> = {
  Open: ["Acknowledged", "Escalated", "Resolved", "Closed"],
  Acknowledged: ["Escalated", "Resolved", "Closed"],
  Escalated: ["Resolved", "Closed", "Acknowledged"],
  Resolved: ["Closed", "Acknowledged"],
  Closed: [],
};

const FILTERS: (QueryStatus | "")[] = ["", "Open", "Acknowledged", "Escalated", "Resolved", "Closed"];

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
    <div className="fixed inset-0 z-40 grid place-items-center bg-slate-900/40 p-4">
      <div className="w-full max-w-lg border border-line bg-white">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-2.5">
          <div>
            <p className="kicker">Query</p>
            <p className="mt-0.5 text-sm font-semibold">{query.subject}</p>
            <p className="text-[11px] text-slate-500">
              {query.order_no || "no order"} · {query.buyer || "—"} · via {query.raised_via} ·{" "}
              {formatDateTime(query.created_at)}
            </p>
          </div>
          <button type="button" className="btn-secondary px-2 py-1 text-[11px]" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="space-y-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={STATUS_TONE[query.status]}>{query.status}</Pill>
            <Pill tone={query.severity === "Critical" || query.severity === "High" ? "bad" : "neutral"}>
              {query.severity}
            </Pill>
            <span className="text-[11px] text-slate-500">
              level {query.escalation_level} · {query.assigned_to || "unassigned"}
            </span>
          </div>
          {query.details ? <p className="text-xs text-slate-600">{query.details}</p> : null}

          <div>
            <p className="label">Move to</p>
            <div className="flex flex-wrap gap-1.5">
              {NEXT[query.status].map((status) => (
                <button
                  key={status}
                  type="button"
                  className="btn-secondary px-2 py-1 text-[11px]"
                  disabled={transition.isPending}
                  onClick={() => void move(status)}
                >
                  {status}
                </button>
              ))}
              {NEXT[query.status].length === 0 ? (
                <span className="text-[11px] text-slate-400">No further transitions.</span>
              ) : null}
            </div>
          </div>

          <label className="block">
            <span className="label">Notes (recorded in history)</span>
            <textarea
              className="field"
              rows={2}
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              placeholder="What happened / what was told to the buyer"
            />
          </label>
          {error ? <ErrorNote error={new Error(error)} /> : null}

          <div className="border-t border-line pt-2">
            <p className="label">History</p>
            {events.isLoading ? (
              <Loading label="Loading events" />
            ) : (
              <ul className="space-y-1">
                {(events.data ?? []).map((event) => (
                  <li key={event.event_id} className="flex items-baseline justify-between gap-2 text-[11px]">
                    <span className="text-slate-600">
                      <span className="font-semibold">{event.event_type}</span> by {event.actor || "—"}
                      {event.old_value ? ` · ${event.old_value} → ${event.new_value}` : ""}
                      {event.details ? ` · ${event.details}` : ""}
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-slate-400">
                      {formatDateTime(event.created_at)}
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

export default function Queries() {
  const { actor } = useAuth();
  const [status, setStatus] = useState<QueryStatus | "">("");
  const list = useQueries(status ? { status } : {});
  const create = useCreateQuery();
  const [selected, setSelected] = useState<QueryRow | null>(null);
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
    total: rows.length,
  };

  async function raise() {
    setError("");
    try {
      await create.mutateAsync({
        order_no: orderNo,
        buyer,
        subject,
        details,
        severity,
      });
      setSubject("");
      setDetails("");
      setOrderNo("");
      setBuyer("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not raise the query.");
    }
  }

  return (
    <>
      <PageHeader
        title="Queries"
        subtitle="Buyer and internal queries — raise, acknowledge, escalate to officials, resolve."
      />

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <KpiCard label="Open" value={counts.open} tone={counts.open ? "warn" : "default"} />
        <KpiCard label="Escalated" value={counts.escalated} tone={counts.escalated ? "bad" : "default"} />
        <KpiCard label="Resolved" value={counts.resolved} tone="good" />
        <KpiCard label="All" value={counts.total} />
      </div>

      <Panel className="mt-3" title="Raise a query" subtitle="Notifies the first official by email">
        <div className="grid gap-2 lg:grid-cols-[160px_160px_minmax(200px,1fr)_120px_auto]">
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
              required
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
          <div className="flex items-end">
            <button
              type="button"
              className="btn-primary h-[34px] w-full"
              disabled={create.isPending || !subject.trim()}
              onClick={() => void raise()}
            >
              {create.isPending ? "Saving..." : "Raise"}
            </button>
          </div>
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
        <p className="mt-1.5 font-mono text-[10px] text-slate-400">raised by {actor}</p>
      </Panel>

      <Panel
        className="mt-3"
        flush
        title="Inbox"
        subtitle={list.data ? `${rows.length} shown` : "loading"}
        actions={
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((value) => (
              <button
                key={value || "all"}
                type="button"
                className={`px-2 py-1 text-[11px] font-semibold ${
                  status === value
                    ? "bg-brand text-white"
                    : "border border-line bg-white text-slate-600"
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
          <div className="px-3">
            <Loading label="Loading queries" />
          </div>
        ) : list.error ? (
          <div className="p-3">
            <ErrorNote error={list.error} />
          </div>
        ) : rows.length === 0 ? (
          <div className="p-3">
            <EmptyState title="No queries in this view" hint="Raise one above." />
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
                      <Pill
                        tone={row.severity === "Critical" || row.severity === "High" ? "bad" : "neutral"}
                      >
                        {row.severity}
                      </Pill>
                    </td>
                    <td>
                      <Pill tone={STATUS_TONE[row.status]}>{row.status}</Pill>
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
