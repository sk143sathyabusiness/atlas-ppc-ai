import {
  Bar,
  BarChart,
  Cell,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Link } from "react-router-dom";

import { useDashboard } from "../api/hooks";
import {
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  Pill,
  Progress,
} from "../components/ui";
import {
  formatCompact,
  formatDate,
  formatPct,
  formatQty,
  stageLabel,
  stageSlug,
  weekLabel,
} from "../lib/format";

function Flag({
  label,
  value,
  tone,
  to,
}: {
  label: string;
  value: number;
  tone: "bad" | "warn" | "neutral";
  to: string;
}) {
  const colors =
    tone === "bad"
      ? "border-rose-200 bg-rose-50 text-rose-700"
      : tone === "warn"
        ? "border-amber-200 bg-amber-50 text-amber-800"
        : "border-line bg-white text-slate-700";
  return (
    <Link to={to} className={`flex items-baseline justify-between border px-3 py-2 ${colors}`}>
      <span className="text-[10px] font-semibold uppercase tracking-[0.08em]">{label}</span>
      <span className="font-mono text-lg font-semibold tabular-nums">{formatQty(value)}</span>
    </Link>
  );
}

export default function Overview() {
  // One request feeds every panel; the backend composes the same cached facts.
  const dashboard = useDashboard();

  if (dashboard.isLoading) return <Loading label="Loading production data" />;
  if (dashboard.error) return <ErrorNote error={dashboard.error} />;

  const payload = dashboard.data;
  if (!payload) return null;

  const { overview: data, stages, trend, buyers, watchlist } = payload;
  const upload = data.last_upload;
  const maxBuyerQty = Math.max(...buyers.map((row) => row.qty), 1);

  return (
    <>
      <PageHeader
        title="Production control"
        subtitle={
          upload
            ? `Last ingest ${upload.file_name} · ${formatDate(upload.created_at)}`
            : "No data loaded. Drop a workbook under Data in."
        }
        actions={
          <>
            <Link to="/uploads" className="btn-secondary">
              Data in
            </Link>
            <Link to="/tna" className="btn-primary">
              Raise TNA
            </Link>
          </>
        }
      />

      <div className="reveal reveal-1 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {[
          ["Orders", formatQty(data.orders), `${formatQty(data.skus)} SKUs`, ""],
          ["PO qty", formatQty(data.po_qty), `${formatQty(data.balance_qty)} balance`, ""],
          ["Shipped", formatQty(data.shipped_qty), formatPct(data.completion_pct), "text-emerald-700"],
          ["Buyers", formatQty(data.buyers), `${formatQty(data.designs)} designs`, ""],
          ["Due 7d", formatQty(data.due_in_7_days), "with balance", "text-amber-700"],
          ["Overdue", formatQty(data.overdue_orders), "ex-factory passed", "text-rose-700"],
          ["Open TNA", formatQty(data.open_tasks), "pending", ""],
          ["Late TNA", formatQty(data.overdue_tasks), "past due", "text-rose-700"],
        ].map(([label, value, hint, tone]) => (
          <div
            key={label}
            className="border border-line bg-white px-3 py-2 transition-[border-color,box-shadow] duration-200 ease-micro hover:border-slate-400 hover:shadow-card"
          >
            <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500">
              {label}
            </p>
            <p className={`font-mono text-xl font-semibold tabular-nums ${tone}`}>{value}</p>
            <p className="truncate text-[10px] text-slate-500">{hint}</p>
          </div>
        ))}
      </div>

      <div className="reveal reveal-2 mt-3 grid gap-2 sm:grid-cols-3">
        <Flag
          label="Overdue orders"
          value={data.overdue_orders}
          tone={data.overdue_orders > 0 ? "bad" : "neutral"}
          to="/orders"
        />
        <Flag
          label="Due within 7 days"
          value={data.due_in_7_days}
          tone={data.due_in_7_days > 0 ? "warn" : "neutral"}
          to="/orders"
        />
        <Flag
          label="Overdue TNA"
          value={data.overdue_tasks}
          tone={data.overdue_tasks > 0 ? "bad" : "neutral"}
          to="/tna"
        />
      </div>

      <Panel
        flush
        className="reveal reveal-3 mt-3"
        title="Needs attention"
        subtitle="Open balance, earliest ex-factory first"
        actions={
          <Link to="/orders" className="text-[11px] font-semibold text-amber-700 hover:underline">
            All orders
          </Link>
        }
      >
        {watchlist.length === 0 ? (
          <p className="p-3 text-xs text-slate-500">
            Nothing open with an ex-factory date. Load a workbook to start.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Buyer</th>
                  <th>Ex-factory</th>
                  <th className="text-right">Balance</th>
                  <th className="text-right">Shipped</th>
                  <th className="w-28">Done</th>
                  <th className="text-right">Timing</th>
                </tr>
              </thead>
              <tbody>
                {watchlist.map((row) => (
                  <tr key={row.order_key}>
                    <td>
                      <Link
                        to={`/orders/${encodeURIComponent(row.order_key)}`}
                        className="font-mono text-[12px] font-semibold text-ink underline-offset-2 hover:underline"
                      >
                        {row.order_no || row.order_key}
                      </Link>
                    </td>
                    <td className="max-w-[160px] truncate">{row.buyer || "-"}</td>
                    <td className="whitespace-nowrap text-xs">{formatDate(row.ex_factory)}</td>
                    <td className="num text-right text-amber-700">
                      {formatQty(row.balance_qty)}
                    </td>
                    <td className="num text-right text-emerald-700">
                      {formatQty(row.shipped_qty)}
                    </td>
                    <td>
                      <Progress value={row.completion_pct} showLabel />
                    </td>
                    <td
                      className={`whitespace-nowrap text-right font-mono text-[11px] ${
                        row.overdue ? "text-rose-700" : "text-slate-500"
                      }`}
                    >
                      {row.days_left < 0
                        ? `${Math.abs(row.days_left)}d late`
                        : row.days_left === 0
                          ? "today"
                          : `${row.days_left}d left`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Panel
          className="xl:col-span-2"
          title="Delivery load"
          subtitle="PO qty by ex-factory week"
          actions={
            <span className="font-mono text-[10px] text-slate-400">8 weeks</span>
          }
        >
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={trend} margin={{ top: 4, right: 4, left: -16, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#e2e8f0" />
                  <XAxis
                    dataKey="week"
                    tickFormatter={weekLabel}
                    tick={{ fontSize: 10, fill: "#64748b" }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    tickFormatter={(value) => formatCompact(Number(value))}
                    tick={{ fontSize: 10, fill: "#64748b" }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(value) => [formatQty(Number(value)), "PO qty"]}
                    labelFormatter={(label) => weekLabel(String(label))}
                    contentStyle={{ borderRadius: 0, borderColor: "#d5dbe3", fontSize: 12 }}
                    isAnimationActive={false}
                  />
                <Bar dataKey="qty" radius={[0, 0, 0, 0]} isAnimationActive={false}>
                  {trend.map((point) => (
                    <Cell key={point.week} fill={point.overdue ? "#be123c" : "#0b1220"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel title="Stage completion" subtitle="Delivered vs ordered">
          {stages.stages.length === 0 ? (
            <p className="py-4 text-xs text-slate-500">No stage rows loaded.</p>
          ) : (
            <ul className="divide-y divide-line">
              {stages.stages.map((stage) => (
                <li key={stage.source} className="flex items-center gap-3 py-1.5">
                  <Link
                    to={`/stages/${stageSlug(stage.source)}`}
                    className="w-24 shrink-0 text-xs font-medium text-slate-700 hover:underline"
                  >
                    {stageLabel(stage.source)}
                  </Link>
                  <div className="flex-1">
                    <Progress
                      value={stage.completion_pct}
                      tone={
                        stage.completion_pct >= 75
                          ? "good"
                          : stage.completion_pct >= 40
                            ? "amber"
                            : "bad"
                      }
                      showLabel
                    />
                  </div>
                  <span className="w-20 text-right font-mono text-[10px] text-slate-500">
                    {formatQty(stage.delivered_qty)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <div className="mt-3 grid gap-3 xl:grid-cols-2">
        <Panel flush title="Top buyers" subtitle="By PO quantity">
          {buyers.length === 0 ? (
            <p className="p-3 text-xs text-slate-500">No buyer data yet.</p>
          ) : (
            <table className="table-base">
              <thead>
                <tr>
                  <th>Buyer</th>
                  <th className="text-right">Orders</th>
                  <th className="text-right">PO qty</th>
                  <th className="w-28">Share</th>
                </tr>
              </thead>
              <tbody>
                {buyers.map((row) => (
                  <tr key={row.buyer}>
                    <td className="max-w-[200px] truncate font-medium">{row.buyer || "-"}</td>
                    <td className="num text-right">{formatQty(row.orders)}</td>
                    <td className="num text-right">{formatQty(row.qty)}</td>
                    <td>
                      <Progress value={(row.qty / maxBuyerQty) * 100} tone="amber" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>

        <Panel
          title="Cut to pack"
          subtitle="Master SKUs and stage mix"
          actions={
            <Link to="/cut-to-pack" className="text-[11px] font-semibold text-amber-700 hover:underline">
              Open
            </Link>
          }
        >
          <>
            <div className="grid grid-cols-4 divide-x divide-line border border-line">
              {[
                ["Orders", formatQty(stages.cut_to_pack.orders)],
                ["PO qty", formatQty(stages.cut_to_pack.ordered_qty)],
                ["Shipped", formatQty(stages.cut_to_pack.delivered_qty)],
                ["Done", formatPct(stages.cut_to_pack.completion_pct)],
              ].map(([label, value]) => (
                <div key={label} className="px-2.5 py-1.5">
                  <p className="text-[10px] uppercase tracking-[0.07em] text-slate-500">
                    {label}
                  </p>
                  <p className="font-mono text-sm font-semibold tabular-nums">{value}</p>
                </div>
              ))}
            </div>
            <div className="mt-2 flex flex-wrap gap-1">
              {stages.cut_to_pack.process_mix.slice(0, 8).map((item) => (
                <Pill key={item.process}>
                  {item.process} · {formatQty(item.skus)}
                </Pill>
              ))}
            </div>
          </>
        </Panel>
      </div>
    </>
  );
}
