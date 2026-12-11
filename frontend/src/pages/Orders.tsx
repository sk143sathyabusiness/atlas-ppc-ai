import { useDeferredValue, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useFilters, useOrders } from "../api/hooks";
import OrderDrawer from "../components/OrderDrawer";
import {
  EmptyState,
  ErrorNote,
  Loading,
  PageHeader,
  Pill,
  Progress,
} from "../components/ui";
import { formatDate, formatQty } from "../lib/format";

export default function Orders() {
  const { orderKey } = useParams();
  const navigate = useNavigate();
  const [buyer, setBuyer] = useState("");
  const [process, setProcess] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const deferredSearch = useDeferredValue(search);

  useEffect(() => {
    setPage(1);
  }, [buyer, process, deferredSearch]);

  const filters = useFilters();
  const orders = useOrders({
    buyer: buyer || undefined,
    process: process || undefined,
    q: deferredSearch || undefined,
    page,
    page_size: 30,
  });

  const activeFilters = Boolean(buyer || process || search);

  return (
    <>
      <PageHeader
        title="Orders"
        subtitle="Search once, scan the numbers, open a row for the full order panel."
        actions={
          <span className="font-mono text-[11px] text-slate-500">
            {orders.data ? `${formatQty(orders.data.total)} orders` : "loading"}
          </span>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border border-line bg-white p-2">
        <input
          className="field min-w-[220px] flex-1"
          placeholder="Order no, buyer, design or process"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          aria-label="Search orders"
        />
        <select
          className="field w-auto"
          value={buyer}
          onChange={(event) => setBuyer(event.target.value)}
          aria-label="Buyer"
          disabled={filters.isLoading}
        >
          <option value="">{filters.isLoading ? "Loading buyers…" : "All buyers"}</option>
          {(filters.data?.buyers ?? []).map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select
          className="field w-auto"
          value={process}
          onChange={(event) => setProcess(event.target.value)}
          aria-label="Process"
          disabled={filters.isLoading}
        >
          <option value="">{filters.isLoading ? "Loading processes…" : "All processes"}</option>
          {(filters.data?.processes ?? []).map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        {activeFilters ? (
          <button
            type="button"
            className="btn-ghost"
            onClick={() => {
              setBuyer("");
              setProcess("");
              setSearch("");
            }}
          >
            Clear
          </button>
        ) : null}
      </div>

      <div className="border border-line bg-white">
        {orders.isLoading ? (
          <div className="px-3">
            <Loading label="Loading orders" />
          </div>
        ) : orders.error ? (
          <div className="p-3">
            <ErrorNote error={orders.error} />
          </div>
        ) : (orders.data?.items ?? []).length === 0 ? (
          <div className="p-3">
            <EmptyState
              title="No orders match"
              hint={
                (filters.data?.buyers.length ?? 1) === 0
                  ? "No master-plan orders are loaded yet. Upload the overall / meeting master workbook under Data in — process order numbers can be searched in TNA Workspace meanwhile."
                  : "Clear the search, or load a workbook under Data in."
              }
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Buyer</th>
                  <th>Ex-factory</th>
                  <th className="text-right">PO qty</th>
                  <th className="text-right">Shipped</th>
                  <th className="text-right">Balance</th>
                  <th className="w-36">Progress</th>
                  <th>Stages</th>
                </tr>
              </thead>
              <tbody>
                {orders.data?.items.map((order) => (
                  <tr
                    key={order.order_key}
                    className="cursor-pointer"
                    onClick={() =>
                      navigate(`/orders/${encodeURIComponent(order.order_key)}`)
                    }
                  >
                    <td>
                      <Link
                        to={`/orders/${encodeURIComponent(order.order_key)}`}
                        className="font-mono text-[12px] font-semibold text-ink underline-offset-2 hover:underline"
                      >
                        {order.order_no || order.order_key}
                      </Link>
                    </td>
                    <td className="max-w-[160px] truncate">{order.buyer || "-"}</td>
                    <td className="whitespace-nowrap text-xs">
                      {formatDate(order.ex_factory)}
                    </td>
                    <td className="num text-right">{formatQty(order.po_qty)}</td>
                    <td className="num text-right text-emerald-700">
                      {formatQty(order.delivered_qty)}
                    </td>
                    <td className="num text-right text-amber-700">
                      {formatQty(order.balance_qty)}
                    </td>
                    <td>
                      <Progress value={order.completion_pct} showLabel />
                    </td>
                    <td>
                      <div className="flex max-w-[190px] flex-wrap gap-1">
                        {order.processes.slice(0, 2).map((tag) => (
                          <Pill key={tag} tone={tag === "CUT TO PACK" ? "info" : "neutral"}>
                            {tag}
                          </Pill>
                        ))}
                        {order.processes.length > 2 ? (
                          <span className="font-mono text-[10px] text-slate-400">
                            +{order.processes.length - 2}
                          </span>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {orders.data && orders.data.pages > 1 ? (
          <div className="flex items-center justify-between border-t border-line px-3 py-2">
            <button
              type="button"
              className="btn-secondary"
              disabled={page <= 1}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
            >
              Previous
            </button>
            <span className="font-mono text-[11px] text-slate-500">
              {orders.data.page} / {orders.data.pages}
            </span>
            <button
              type="button"
              className="btn-secondary"
              disabled={page >= orders.data.pages}
              onClick={() => setPage((value) => value + 1)}
            >
              Next
            </button>
          </div>
        ) : null}
      </div>

      {orderKey ? <OrderDrawer orderKey={orderKey} /> : null}
    </>
  );
}
