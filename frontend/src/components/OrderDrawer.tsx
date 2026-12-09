import { useEffect } from "react";
import { useNavigate } from "react-router-dom";

import { useOrder } from "../api/hooks";
import { formatDate, formatDateTime, formatQty } from "../lib/format";
import { EmptyState, ErrorNote, Loading, Pill, Progress } from "./ui";

export default function OrderDrawer({ orderKey }: { orderKey: string }) {
  const navigate = useNavigate();
  const order = useOrder(orderKey);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") navigate("/orders");
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);

  const detail = order.data;

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button
        type="button"
        aria-label="Close order panel"
        className="absolute inset-0 bg-ink/35"
        onClick={() => navigate("/orders")}
      />
      <aside className="relative flex h-full w-full max-w-2xl flex-col border-l border-line bg-white shadow-drawer">
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <p className="kicker">Order detail</p>
            <h2 className="mt-0.5 text-lg font-semibold">
              {detail?.order_no || orderKey}
            </h2>
            {detail ? (
              <p className="text-[11px] text-slate-500">
                {detail.buyer || "No buyer"} · ex-factory {formatDate(detail.ex_factory)}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className="btn-secondary px-2 py-1 text-[11px]"
            onClick={() => navigate("/orders")}
          >
            Close (Esc)
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto">
          {order.isLoading ? (
            <div className="p-4">
              <Loading label="Loading order" />
            </div>
          ) : order.error ? (
            <div className="p-4">
              <ErrorNote error={order.error} />
            </div>
          ) : !detail ? (
            <div className="p-4">
              <EmptyState title="Order not found" hint="Reload the order list and try again." />
            </div>
          ) : (
            <div>
              <div className="grid grid-cols-4 divide-x divide-line border-b border-line">
                {[
                  ["PO qty", formatQty(detail.po_qty), ""],
                  ["Shipped", formatQty(detail.shipped_qty), "text-emerald-700"],
                  ["Balance", formatQty(detail.balance_qty), "text-amber-700"],
                  ["SKU rows", formatQty(detail.skus.length), ""],
                ].map(([label, value, tone]) => (
                  <div key={label} className="px-3 py-2">
                    <p className="text-[10px] uppercase tracking-[0.08em] text-slate-500">
                      {label}
                    </p>
                    <p className={`font-mono text-base font-semibold tabular-nums ${tone}`}>
                      {value}
                    </p>
                  </div>
                ))}
              </div>

              <div className="border-b border-line px-4 py-2">
                <Progress
                  value={detail.po_qty ? (detail.delivered_qty / detail.po_qty) * 100 : 0}
                  showLabel
                />
                <div className="mt-2 flex flex-wrap gap-1">
                  {detail.processes.map((tag) => (
                    <Pill key={tag} tone={tag === "CUT TO PACK" ? "info" : "neutral"}>
                      {tag}
                    </Pill>
                  ))}
                </div>
              </div>

              <section className="border-b border-line">
                <h3 className="border-b border-line px-4 py-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-500">
                  Order plan
                </h3>
                <div className="overflow-x-auto">
                  <table className="table-base">
                    <thead>
                      <tr>
                        <th>Design</th>
                        <th>Colour</th>
                        <th className="text-right">PO</th>
                        <th>Ex-factory</th>
                        <th>Process</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.skus.map((sku) => (
                        <tr key={sku.id}>
                          <td className="font-medium">{sku.design_no || "-"}</td>
                          <td>{sku.colour || "-"}</td>
                          <td className="num text-right">{formatQty(sku.po_qty)}</td>
                          <td className="whitespace-nowrap text-xs">
                            {formatDate(sku.ex_factory)}
                          </td>
                          <td className="max-w-[150px] truncate text-[11px] text-slate-500">
                            {sku.process_raw || "-"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="border-b border-line">
                <h3 className="border-b border-line px-4 py-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-500">
                  Stage progress
                </h3>
                {detail.stages.length === 0 ? (
                  <p className="px-4 py-3 text-xs text-slate-500">
                    No stage rows for this order yet.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="table-base">
                      <thead>
                        <tr>
                          <th>Source</th>
                          <th>Design</th>
                          <th className="text-right">Ordered</th>
                          <th className="text-right">Done</th>
                          <th className="text-right">Balance</th>
                          <th>Commitment</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.stages.map((stage) => (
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

              <section className="border-b border-line px-4 py-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-500">
                    TNA tasks
                  </h3>
                  <span className="font-mono text-[10px] text-slate-400">
                    {detail.tasks.length} task(s)
                  </span>
                </div>
                {detail.tasks.length === 0 ? (
                  <p className="mt-2 text-xs text-slate-500">No tasks raised for this order.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-line border border-line">
                    {detail.tasks.map((task) => (
                      <li key={task.task_id} className="flex items-start justify-between gap-3 px-2.5 py-2">
                        <div>
                          <p className="text-xs font-medium text-slate-800">{task.title}</p>
                          <p className="text-[11px] text-slate-500">
                            {task.assigned_process} · due {formatDateTime(task.due_at)}
                          </p>
                        </div>
                        <Pill
                          tone={
                            task.status === "Completed"
                              ? "good"
                              : task.is_overdue
                                ? "bad"
                                : "warn"
                          }
                        >
                          {task.is_overdue ? `${task.days_overdue}d late` : task.status}
                        </Pill>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="px-4 py-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-500">
                    Commitments &amp; history
                  </h3>
                  <span className="font-mono text-[10px] text-slate-400">
                    {detail.commitments.length} / {detail.history.length}
                  </span>
                </div>
                <dl className="mt-2 grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
                  {detail.commitments.slice(0, 6).map((item) => (
                    <div key={item.entity_key} className="flex justify-between gap-2 border-b border-slate-100 py-1">
                      <dt className="text-slate-500">
                        {item.process || "-"} · {item.design_no || "all"}
                      </dt>
                      <dd className="font-mono text-[11px]">{formatDate(item.revised_commitment)}</dd>
                    </div>
                  ))}
                  {detail.history.slice(0, 10).map((event) => (
                    <div key={event.event_id} className="flex justify-between gap-2 border-b border-slate-100 py-1">
                      <dt className="truncate text-slate-500">
                        {event.event_type} · {event.actor_process || "system"}
                      </dt>
                      <dd className="shrink-0 font-mono text-[10px] text-slate-400">
                        {formatDateTime(event.created_at)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </section>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
