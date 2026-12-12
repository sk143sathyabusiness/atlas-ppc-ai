import { useDeferredValue, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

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
import {
  listViews,
  saveView,
  getViewFromUrl,
  searchParamsToParams,
  applyViewToUrl,
  clearViewFromUrl,
} from "../lib/savedViews";
import { RefreshButton } from "../components/ui";

export default function Orders() {
  const { orderKey } = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [buyer, setBuyer] = useState("");
  const [process, setProcess] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [saveName, setSaveName] = useState("");
  const deferredSearch = useDeferredValue(search);

  // Restore view from URL param on mount
  useEffect(() => {
    const viewId = getViewFromUrl();
    if (viewId) {
      const view = listViews("orders").find((v) => v.id === viewId);
      if (view) {
        setBuyer(view.params.buyer as string ?? "");
        setProcess(view.params.process as string ?? "");
        setSearch(view.params.q as string ?? "");
        setPage(Number(view.params.page) || 1);
      }
    } else {
      // Parse existing URL params if no view param
      const params = searchParamsToParams(searchParams);
      if (params.buyer) setBuyer(params.buyer as string);
      if (params.process) setProcess(params.process as string);
      if (params.q) setSearch(params.q as string);
      if (params.page) setPage(Number(params.page));
    }
  }, [searchParams]);

  useEffect(() => {
    setPage(1);
  }, [buyer, process, deferredSearch]);

  // Sync URL params when filters change (without view param)
  useEffect(() => {
    const viewId = getViewFromUrl();
    if (!viewId) {
      const sp = new URLSearchParams();
      if (buyer) sp.set("buyer", buyer);
      if (process) sp.set("process", process);
      if (search) sp.set("q", search);
      if (page > 1) sp.set("page", String(page));
      setSearchParams(sp, { replace: true });
    }
  }, [buyer, process, search, page, setSearchParams]);

  const filters = useFilters();
  const orders = useOrders({
    buyer: buyer || undefined,
    process: process || undefined,
    q: deferredSearch || undefined,
    page,
    page_size: 30,
  });

  const activeFilters = Boolean(buyer || process || search);
  const savedViews = listViews("orders");

  const handleSaveView = () => {
    const view = saveView({
      name: saveName || `Orders view ${new Date().toLocaleTimeString()}`,
      page: "orders",
      params: { buyer, process, q: search, page },
    });
    applyViewToUrl(view);
    setShowSaveDialog(false);
    setSaveName("");
  };

  return (
    <>
      <PageHeader
        title="Orders"
        subtitle="Search once, scan the numbers, open a row for the full order panel."
        step="orders"
        source="master plan workbook · ex-factory dates and PO qty"
        actions={
          <>
            <span className="font-mono text-[11px] text-slate-500 mr-3">
              {orders.data ? `${formatQty(orders.data.total)} orders` : "loading"}
            </span>
            {savedViews.length > 0 ? (
              <select
                className="field w-auto"
                value={getViewFromUrl() || ""}
                onChange={(event) => {
                  const viewId = event.target.value;
                  if (viewId) {
                    const view = savedViews.find((v) => v.id === viewId);
                    if (view) {
                      applyViewToUrl(view);
                      window.location.reload();
                    }
                  } else {
                    clearViewFromUrl();
                    setBuyer("");
                    setProcess("");
                    setSearch("");
                    setPage(1);
                  }
                }}
                aria-label="Saved views"
              >
                <option value="">Saved views…</option>
                {savedViews.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            ) : null}
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setSaveName("");
                setShowSaveDialog(true);
              }}
            >
              Save view
            </button>
            <RefreshButton onRefresh={() => void orders.refetch()} />
          </>
        }
      />

      {showSaveDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-brand/40 p-4">
          <div className="w-full max-w-sm rounded-panel border border-line bg-paper p-4 shadow-drawer">
            <h3 className="font-semibold mb-3">Save current view</h3>
            <input
              className="field w-full mb-3"
              placeholder="View name"
              value={saveName}
              onChange={(event) => setSaveName(event.target.value)}
              autoFocus
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowSaveDialog(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={handleSaveView}
                disabled={!saveName.trim()}
              >
                Save
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="mb-3 flex flex-wrap items-center gap-2 rounded-panel border border-line bg-paper p-2 shadow-card">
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

      <div className="card overflow-hidden">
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
