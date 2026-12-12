import { useState } from "react";
import { useParams } from "react-router-dom";

import { usePortal, usePortalQuery } from "../api/hooks";
import { EmptyState, ErrorNote, Loading, Pill, Progress, RefreshButton } from "../components/ui";
import { formatDate, formatDateTime, formatPct, formatQty } from "../lib/format";

function Header({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
      <div className="flex items-center gap-3">
        <img src="/atlas-logo.jpg" alt="ATLAS" className="h-10 w-auto" width={58} height={40} />
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h1>
          {subtitle ? <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p> : null}
        </div>
      </div>
      {actions ? (
        <div className="flex items-end gap-2">{actions}</div>
      ) : null}
    </div>
  );
}

function RaiseQuery({ token }: { token: string }) {
  const raise = usePortalQuery(token);
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [severity, setSeverity] = useState("Normal");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    setError("");
    try {
      await raise.mutateAsync({ subject, details, severity });
      setDone(true);
      setSubject("");
      setDetails("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not send the query.");
    }
  }

  if (done) {
    return (
      <div className="border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
        Query sent to the ATLAS team. You will see status updates on this page.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="grid gap-2 sm:grid-cols-[1fr_140px]">
        <label className="block">
          <span className="label">Subject</span>
          <input
            className="field"
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            placeholder="What do you need to know?"
            required
          />
        </label>
        <label className="block">
          <span className="label">Priority</span>
          <select
            className="field"
            value={severity}
            onChange={(event) => setSeverity(event.target.value)}
          >
            {["Low", "Normal", "High", "Critical"].map((level) => (
              <option key={level}>{level}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="block">
        <span className="label">Details</span>
        <textarea
          className="field"
          rows={3}
          value={details}
          onChange={(event) => setDetails(event.target.value)}
          placeholder="Add any context — quantities, dates, colour, quantity pending…"
        />
      </label>
      <button
        type="button"
        className="btn-primary"
        disabled={raise.isPending || !subject.trim()}
        onClick={() => void submit()}
      >
        {raise.isPending ? "Sending..." : "Send query"}
      </button>
      {error ? <ErrorNote error={new Error(error)} /> : null}
    </div>
  );
}

export default function Portal() {
  const { token } = useParams();
  const portal = usePortal(token);

  if (portal.isLoading) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <Header title="Order status" />
        <Loading label="Opening your order…" />
      </div>
    );
  }

  if (portal.error || !portal.data) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <Header title="Order status" />
        <div className="card px-4 py-8">
          <p className="text-sm font-semibold text-slate-700">This link is not valid</p>
          <p className="mt-1 text-xs text-slate-500">
            It may have expired or been revoked. Ask your ATLAS contact for a fresh link.
          </p>
        </div>
      </div>
    );
  }

  const { order, queries, buyer, expires_at } = portal.data;
  const pct = order.po_qty ? (order.delivered_qty / order.po_qty) * 100 : 0;
  const openQueries = queries.filter((row) => row.status !== "Closed" && row.status !== "Resolved");

  return (
    <div className="mx-auto min-h-dvh bg-shell px-4 py-6 sm:px-6">
      <Header
        title={order.order_no || "Order status"}
        subtitle={
          [
            buyer || order.buyer,
            `ex-factory ${formatDate(order.ex_factory)}`,
            expires_at ? `link valid to ${formatDate(expires_at)}` : null,
          ]
            .filter(Boolean)
            .join(" · ") || undefined
        }
        actions={
          <RefreshButton onRefresh={() => void portal.refetch()} />
        }
      />

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="border border-line bg-white px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">PO qty</p>
          <p className="mt-0.5 font-mono text-xl font-semibold tabular-nums">
            {formatQty(order.po_qty)}
          </p>
        </div>
        <div className="border border-line bg-white px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
            Shipped
          </p>
          <p className="mt-0.5 font-mono text-xl font-semibold tabular-nums text-emerald-700">
            {formatQty(order.delivered_qty)}
          </p>
        </div>
        <div className="border border-line bg-white px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
            Balance
          </p>
          <p className="mt-0.5 font-mono text-xl font-semibold tabular-nums text-amber-700">
            {formatQty(order.balance_qty)}
          </p>
        </div>
        <div className="border border-line bg-white px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
            Completion
          </p>
          <p className="mt-0.5 font-mono text-xl font-semibold tabular-nums">
            {formatPct(pct)}
          </p>
        </div>
      </div>

      <div className="card mt-3 px-4 py-3">
        <Progress value={pct} showLabel />
        <div className="mt-2 flex flex-wrap gap-1">
          {order.processes.map((tag) => (
            <Pill key={tag} tone={tag === "CUT TO PACK" ? "info" : "neutral"}>
              {tag}
            </Pill>
          ))}
        </div>
      </div>

      <section className="card mt-3">
        <h2 className="border-b border-line px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-700">
          Stage progress
        </h2>
        {order.stages.length === 0 ? (
          <p className="px-4 py-4 text-xs text-slate-500">Stage data will appear once loaded.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Design</th>
                  <th className="text-right">Ordered</th>
                  <th className="text-right">Done</th>
                  <th className="text-right">Balance</th>
                  <th>Commitment</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {order.stages.map((stage) => (
                  <tr key={stage.id}>
                    <td className="text-[10px] font-semibold uppercase text-slate-500">
                      {stage.source}
                    </td>
                    <td>{stage.design_no || "-"}</td>
                    <td className="num text-right">{formatQty(stage.order_qty)}</td>
                    <td className="num text-right">{formatQty(stage.delivered_qty)}</td>
                    <td className="num text-right">{formatQty(stage.balance_qty)}</td>
                    <td className="whitespace-nowrap text-xs">
                      {formatDate(stage.commitment_date)}
                    </td>
                    <td className="text-xs">{stage.status || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card mt-3">
        <h2 className="border-b border-line px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-700">
          Order plan
        </h2>
        <div className="overflow-x-auto">
          <table className="table-base">
            <thead>
              <tr>
                <th>Design</th>
                <th>Colour</th>
                <th className="text-right">PO</th>
                <th>Ex-factory</th>
              </tr>
            </thead>
            <tbody>
              {order.skus.map((sku) => (
                <tr key={sku.id}>
                  <td className="font-medium">{sku.design_no || "-"}</td>
                  <td>{sku.colour || "-"}</td>
                  <td className="num text-right">{formatQty(sku.po_qty)}</td>
                  <td className="whitespace-nowrap text-xs">{formatDate(sku.ex_factory)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <section className="card">
          <h2 className="border-b border-line px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-700">
            Your queries ({openQueries.length} open)
          </h2>
          {queries.length === 0 ? (
            <EmptyState title="No queries yet" hint="Raise one using the form." />
          ) : (
            <ul className="divide-y divide-line">
              {queries.map((row) => (
                <li key={row.query_id} className="flex items-start justify-between gap-3 px-4 py-2.5">
                  <div>
                    <p className="text-xs font-medium text-slate-800">{row.subject}</p>
                    <p className="text-[11px] text-slate-500">
                      {formatDateTime(row.created_at)} · {row.assigned_to || "ATLAS team"}
                    </p>
                  </div>
                  <Pill
                    tone={
                      row.status === "Resolved" || row.status === "Closed"
                        ? "good"
                        : row.status === "Escalated"
                          ? "bad"
                          : "warn"
                    }
                  >
                    {row.status}
                  </Pill>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <h2 className="border-b border-line px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-700">
            Raise a query
          </h2>
          <div className="p-3">
            <RaiseQuery token={token ?? ""} />
          </div>
        </section>
      </div>

      <p className="mt-6 text-center text-[10px] uppercase tracking-[0.14em] text-slate-400">
        ATLAS PPC control · order status portal
      </p>
    </div>
  );
}
