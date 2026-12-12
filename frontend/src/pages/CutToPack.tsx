import { Link } from "react-router-dom";

import { useOrders, useStages } from "../api/hooks";
import {
  EmptyState,
  ErrorNote,
  KpiCard,
  Loading,
  PageHeader,
  Panel,
  Progress,
} from "../components/ui";
import { formatDate, formatPct, formatQty } from "../lib/format";
import { RefreshButton } from "../components/ui";

export default function CutToPack() {
  const stages = useStages();
  const orders = useOrders({ process: "CUT TO PACK", page_size: 50 });
  const cut = stages.data?.cut_to_pack;
  const maxSkus = Math.max(...(cut?.process_mix ?? []).map((item) => item.skus), 1);

  return (
    <>
      <PageHeader
        title="Cut to pack"
        subtitle="Every master SKU flows through cut-to-pack; this is the stage mix."
        step="stages"
        source="cut-to-pack ledger + master SKU list"
        actions={
          <>
            <Link to="/" className="btn-secondary">
              Back to overview
            </Link>
            <RefreshButton onRefresh={() => void stages.refetch()} />
          </>
        }
      />

      {stages.isLoading ? (
        <Loading label="Loading cut to pack" />
      ) : stages.error ? (
        <ErrorNote error={stages.error} />
      ) : !cut ? (
        <EmptyState title="No master data loaded" hint="Ingest the meeting file under Data in." />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <KpiCard label="Orders" value={formatQty(cut.orders)} hint={`${formatQty(cut.rows)} SKUs`} />
            <KpiCard label="PO quantity" value={formatQty(cut.ordered_qty)} />
            <KpiCard label="Shipped" value={formatQty(cut.delivered_qty)} tone="good" />
            <KpiCard
              label="Completion"
              value={formatPct(cut.completion_pct)}
              hint={`${formatQty(cut.balance_qty)} balance`}
              tone={cut.completion_pct >= 75 ? "good" : cut.completion_pct >= 40 ? "warn" : "bad"}
            />
          </div>

          <div className="mt-3 grid gap-3 xl:grid-cols-2">
            <Panel flush title="Stage mix" subtitle="SKUs reaching each process">
              <table className="table-base">
                <thead>
                  <tr>
                    <th>Process</th>
                    <th className="text-right">SKUs</th>
                    <th className="w-32">Share</th>
                  </tr>
                </thead>
                <tbody>
                  {cut.process_mix.map((item) => (
                    <tr key={item.process}>
                      <td className="font-medium">{item.process}</td>
                      <td className="num text-right">{formatQty(item.skus)}</td>
                      <td>
                        <Progress value={(item.skus / maxSkus) * 100} tone="brand" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>

            <Panel title="Completion" subtitle="Delivered against ordered">
              <div className="rounded-tile border border-line bg-[#fbf9f4] px-4 py-4">
                <p className="font-mono text-4xl font-semibold tabular-nums">
                  {formatPct(cut.completion_pct)}
                </p>
                <div className="mt-3">
                  <Progress value={cut.completion_pct} tone="amber" />
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-2 text-xs">
                  <div className="flex justify-between border-b border-line py-1">
                    <dt className="text-slate-500">Ordered</dt>
                    <dd className="num">{formatQty(cut.ordered_qty)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-line py-1">
                    <dt className="text-slate-500">Shipped</dt>
                    <dd className="num">{formatQty(cut.delivered_qty)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-line py-1">
                    <dt className="text-slate-500">Balance</dt>
                    <dd className="num text-amber-700">{formatQty(cut.balance_qty)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-line py-1">
                    <dt className="text-slate-500">SKU rows</dt>
                    <dd className="num">{formatQty(cut.rows)}</dd>
                  </div>
                </dl>
              </div>
            </Panel>
          </div>
        </>
      )}

      <Panel className="mt-3" flush title="Cut-to-pack orders" subtitle="First 50 matching">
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
            <EmptyState title="No cut-to-pack orders" />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Buyer</th>
                  <th className="text-right">PO qty</th>
                  <th className="text-right">Delivered</th>
                  <th className="text-right">Balance</th>
                  <th>Ex-factory</th>
                  <th className="w-36">Progress</th>
                </tr>
              </thead>
              <tbody>
                {orders.data?.items.map((order) => (
                  <tr key={order.order_key}>
                    <td>
                      <Link
                        to={`/orders/${encodeURIComponent(order.order_key)}`}
                        className="font-mono text-[12px] font-semibold hover:underline"
                      >
                        {order.order_no || order.order_key}
                      </Link>
                    </td>
                    <td>{order.buyer || "-"}</td>
                    <td className="num text-right">{formatQty(order.po_qty)}</td>
                    <td className="num text-right text-emerald-700">
                      {formatQty(order.delivered_qty)}
                    </td>
                    <td className="num text-right text-amber-700">
                      {formatQty(order.balance_qty)}
                    </td>
                    <td className="whitespace-nowrap text-xs">{formatDate(order.ex_factory)}</td>
                    <td>
                      <Progress value={order.completion_pct} showLabel />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}
