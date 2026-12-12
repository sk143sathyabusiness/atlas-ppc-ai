import { Link } from "react-router-dom";
import { lazy, Suspense } from "react";

import { useDashboard, useMailHealth, useQueries } from "../api/hooks";
import { RefreshButton } from "../components/ui";

const OverviewTrendChart = lazy(() => import("./OverviewTrendChart"));
const QueryVolumeChart = lazy(() => import("./QueryVolumeChart"));
import {
  AlertBanner,
  EmptyState,
  ErrorNote,
  KpiCard,
  Panel,
  PageSkeleton,
  Pill,
  Progress,
} from "../components/ui";
import { formatDate, formatPct, formatQty, stageLabel, stageSlug } from "../lib/format";
import { forecastNextWeek } from "../lib/insights";

function Arrow() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="shrink-0 transition-transform duration-200 ease-micro group-hover/action:translate-x-0.5"
    >
      <path d="M3 7h8M7.5 3.5 11 7l-3.5 3.5" />
    </svg>
  );
}

function Ring({ pct }: { pct: number }) {
  const value = Math.max(0, Math.min(100, pct));
  return (
    <div
      className="relative grid h-[132px] w-[132px] shrink-0 place-items-center rounded-full"
      style={{
        background: `conic-gradient(#9c5117 ${value * 3.6}deg, #ece7db ${value * 3.6}deg)`,
      }}
      role="img"
      aria-label={`${formatPct(value)} of PO quantity shipped`}
    >
      <div className="grid h-[112px] w-[112px] place-items-center rounded-full bg-paper text-center shadow-[inset_0_1px_0_rgba(255,255,255,0.9)]">
        <div>
          <p className="font-mono text-[26px] font-semibold leading-none tracking-tight tabular-nums text-ink">
            {formatPct(value)}
          </p>
          <p className="mt-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-500">
            shipped
          </p>
        </div>
      </div>
    </div>
  );
}

function ActionRow({
  to,
  title,
  detail,
  urgent = false,
}: {
  to: string;
  title: string;
  detail: string;
  urgent?: boolean;
}) {
  return (
    <Link to={to} className="group/action -mx-2 flex items-start gap-2.5 rounded-lg px-2 py-2.5 transition-colors duration-200 hover:bg-[#f7f4ed]">
      <span
        aria-hidden
        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${urgent ? "bg-rose-500" : "bg-accent"}`}
      />
      <span className="min-w-0 flex-1">
        <span className="block text-[12.5px] font-medium leading-snug text-slate-800">{title}</span>
        <span className="mt-0.5 block text-[11px] leading-relaxed text-slate-500">{detail}</span>
      </span>
      <span className="mt-0.5 text-slate-400 group-hover/action:text-accent">
        <Arrow />
      </span>
    </Link>
  );
}

export default function Overview() {
  // One request feeds every panel; the backend composes the same cached facts.
  const dashboard = useDashboard();
  const mailHealth = useMailHealth();
  const queries = useQueries();

  if (dashboard.isLoading) return <PageSkeleton />;
  if (dashboard.error)
    return <ErrorNote error={dashboard.error} onRetry={() => void dashboard.refetch()} />;

  const payload = dashboard.data;
  if (!payload) return null;

  const { overview: data, stages, trend, buyers, watchlist } = payload;
  const upload = data.last_upload;
  const maxBuyerQty = Math.max(...buyers.map((row) => row.qty), 1);
  const hasData = data.orders > 0 || data.po_qty > 0;

  const onTrack = data.orders > 0 ? data.orders - data.overdue_orders : 0;
  const weakest = stages.stages.reduce<{ source: string; pct: number } | null>(
    (low, stage) =>
      low === null || stage.completion_pct < low.pct
        ? { source: stage.source, pct: stage.completion_pct }
        : low,
    null,
  );

  const queryRows = queries.data ?? [];
  const criticalHighOpen = queryRows.filter(
    (row) =>
      (row.severity === "Critical" || row.severity === "High") &&
      row.status !== "Resolved" &&
      row.status !== "Closed",
  ).length;
  const queryForecast = forecastNextWeek(queryRows);

  return (
    <>
      {mailHealth.data && !mailHealth.data.smtp_configured ? (
        <div className="mb-4">
          <AlertBanner tone="warn" title="Outbound mail not configured">
            Notifications from Support will be logged as skipped until SMTP / mail API env vars are set on the API.
            {" "}
            <Link to="/support" className="font-semibold underline underline-offset-2">
              Open Support
            </Link>
          </AlertBanner>
        </div>
      ) : null}

      <section className="reveal grid items-start gap-6 border-b border-line pb-7 xl:grid-cols-[1.3fr_0.7fr]">
        <div className="min-w-0">
          <p className="kicker">
            Live order book · {new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short" })}
          </p>
          <h1 className="mt-2 max-w-[18ch] text-[34px] font-semibold leading-[0.98] tracking-[-0.035em] text-ink sm:text-[44px]">
            Shipments, stages and slippage.
          </h1>
          <p className="mt-3 max-w-[58ch] text-[13.5px] leading-relaxed text-slate-600">
            {hasData ? (
              <>
                <span className="font-mono tabular-nums text-ink">{formatQty(data.orders)}</span> orders
                across <span className="font-mono tabular-nums text-ink">{formatQty(data.buyers)}</span> buyers,{" "}
                <span className="font-mono tabular-nums text-ink">{formatQty(data.skus)}</span> SKUs on the book.
                {" "}
                {data.overdue_orders > 0
                  ? `${formatQty(data.overdue_orders)} have passed their ex-factory date.`
                  : "Nothing has passed its ex-factory date."}
              </>
            ) : (
              "No workbook ingested yet. Drop the first plan under Data in and every panel fills from it."
            )}
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-2">
            <Link to="/orders" className="btn-primary">
              Open order book
            </Link>
            <Link to="/tna" className="btn-secondary">
              Raise TNA
            </Link>
            <Link to="/uploads" className="btn-ghost">
              Data in
            </Link>
            <RefreshButton onRefresh={() => void dashboard.refetch()} />
          </div>
          <p className="mt-5 text-[11px] text-slate-500">
            {upload
              ? `Last ingest ${upload.file_name} · ${formatDate(upload.created_at)}`
              : "No ingest recorded · upload an Excel plan to begin"}
          </p>
        </div>

        <div className="rounded-panel border border-line bg-paper p-4 shadow-card">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-slate-500">
              Position today
            </p>
            <Pill tone={data.overdue_orders > 0 ? "bad" : hasData ? "good" : "neutral"}>
              {data.overdue_orders > 0 ? `${formatQty(data.overdue_orders)} late` : hasData ? "on schedule" : "no data"}
            </Pill>
          </div>
          <div className="mt-4 flex items-center gap-5">
            <Ring pct={data.completion_pct} />
            <div className="min-w-0 flex-1">
              <div className="ledger">
                <span className="text-[11px] text-slate-500">PO qty</span>
                <span className="num font-semibold text-ink">{formatQty(data.po_qty)}</span>
              </div>
              <div className="ledger">
                <span className="text-[11px] text-slate-500">Shipped</span>
                <span className="num font-semibold text-emerald-700">{formatQty(data.shipped_qty)}</span>
              </div>
              <div className="ledger">
                <span className="text-[11px] text-slate-500">Balance</span>
                <span className="num font-semibold text-amber-700">{formatQty(data.balance_qty)}</span>
              </div>
            </div>
          </div>
          <div className="mt-3 grid grid-cols-2 divide-x divide-line border-t border-line pt-3">
            <div className="pr-3">
              <p className="text-[10px] uppercase tracking-[0.08em] text-slate-500">Inside ex-factory</p>
              <p className="num mt-0.5 text-lg font-semibold text-ink">
                {hasData ? `${formatQty(onTrack)} / ${formatQty(data.orders)}` : "-"}
              </p>
            </div>
            <div className="pl-3">
              <p className="text-[10px] uppercase tracking-[0.08em] text-slate-500">Due in 7 days</p>
              <p className="num mt-0.5 text-lg font-semibold text-amber-700">
                {formatQty(data.due_in_7_days)}
              </p>
            </div>
          </div>
        </div>
      </section>

      <div className="reveal reveal-1 mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Orders on book"
          value={formatQty(data.orders)}
          hint={`${formatQty(data.designs)} designs · ${formatQty(data.skus)} SKUs`}
        />
        <KpiCard
          label="Due within 7 days"
          value={formatQty(data.due_in_7_days)}
          hint="still carrying balance"
          tone={data.due_in_7_days > 0 ? "warn" : "default"}
        />
        <KpiCard
          label="Past ex-factory"
          value={formatQty(data.overdue_orders)}
          hint={data.overdue_orders > 0 ? "needs a recovery date" : "none late"}
          tone={data.overdue_orders > 0 ? "bad" : "good"}
        />
        <KpiCard
          label="Late TNA"
          value={formatQty(data.overdue_tasks)}
          hint={`${formatQty(data.open_tasks)} tasks still open`}
          tone={data.overdue_tasks > 0 ? "bad" : "default"}
        />
      </div>

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Panel
          flush
          className="reveal reveal-2 xl:col-span-2"
          eyebrow="01"
          title="Needs attention"
          subtitle="Open balance, earliest ex-factory first"
          actions={
            <Link to="/orders" className="text-[11px] font-semibold text-accent hover:underline">
              All orders
            </Link>
          }
        >
          {watchlist.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="Nothing waiting on a date"
                hint="Load a workbook with ex-factory dates and the eight most urgent orders land here."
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
                    <th className="text-right">Balance</th>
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
                      <td className="max-w-[150px] truncate">{row.buyer || "-"}</td>
                      <td className="whitespace-nowrap text-xs">{formatDate(row.ex_factory)}</td>
                      <td className="num text-right font-semibold text-amber-700">
                        {formatQty(row.balance_qty)}
                      </td>
                      <td>
                        <Progress value={row.completion_pct} showLabel />
                      </td>
                      <td
                        className={`whitespace-nowrap text-right font-mono text-[11px] ${
                          row.overdue ? "font-semibold text-rose-700" : "text-slate-500"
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

        <Panel
          className="reveal reveal-3"
          eyebrow="02"
          title="Act next"
          subtitle="Ranked by what breaks first"
        >
          <div className="divide-y divide-[#efebe2]">
            {data.overdue_orders > 0 ? (
              <ActionRow
                to="/orders"
                urgent
                title={`Recover ${formatQty(data.overdue_orders)} overdue orders`}
                detail="Ex-factory has passed while balance is still open."
              />
            ) : null}
            {data.due_in_7_days > 0 ? (
              <ActionRow
                to="/orders"
                title={`Confirm capacity for ${formatQty(data.due_in_7_days)} orders`}
                detail="Ex-factory inside the next seven days."
              />
            ) : null}
            {data.overdue_tasks > 0 ? (
              <ActionRow
                to="/tna"
                urgent
                title={`Clear ${formatQty(data.overdue_tasks)} late TNA tasks`}
                detail={`${formatQty(data.open_tasks)} tasks open across the workspace.`}
              />
            ) : null}
            {weakest && weakest.pct < 100 ? (
              <ActionRow
                to={`/stages/${stageSlug(weakest.source)}`}
                title={`Push ${stageLabel(weakest.source)} to commitment`}
                detail={`Weakest stage on the book at ${formatPct(weakest.pct)} delivered.`}
              />
            ) : null}
            {data.overdue_orders === 0 && data.due_in_7_days === 0 && data.overdue_tasks === 0 && !weakest ? (
              <p className="py-3 text-xs leading-relaxed text-slate-500">
                Nothing urgent. Load a workbook to wake the workspace up.
              </p>
            ) : null}
          </div>
          <Link
            to="/workflow"
            className="mt-3 flex items-center justify-between rounded-lg border border-line bg-[#fbf9f4] px-3 py-2 text-[11px] font-semibold text-slate-700 transition-colors duration-200 hover:border-[#cdc4b3] hover:text-ink"
          >
            Trace the full workflow
            <Arrow />
          </Link>
        </Panel>
      </div>

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Panel
          className="reveal reveal-2 xl:col-span-2"
          eyebrow="03"
          title="Delivery load"
          subtitle="PO qty by ex-factory week"
          actions={<span className="font-mono text-[10px] text-slate-400">8 weeks</span>}
        >
          {trend.length === 0 ? (
            <EmptyState title="No delivery weeks yet" hint="Dates from the order book build this chart." />
          ) : (
            <div className="h-60">
              <Suspense fallback={<div className="h-full animate-pulse rounded-panel bg-[#f7f4ed]" />}>
                <OverviewTrendChart trend={trend} />
              </Suspense>
            </div>
          )}
        </Panel>

        <Panel eyebrow="04" title="Top buyers" subtitle="Share of PO qty">
          {buyers.length === 0 ? (
            <EmptyState title="No buyers yet" />
          ) : (
            <ul className="divide-y divide-[#efebe2]">
              {buyers.slice(0, 6).map((row) => (
                <li key={row.buyer} className="py-2.5 first:pt-0 last:pb-0">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="min-w-0 truncate text-[12.5px] font-medium text-slate-800">
                      {row.buyer || "-"}
                    </p>
                    <p className="num shrink-0 font-semibold text-ink">{formatQty(row.qty)}</p>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2">
                    <div className="flex-1">
                      <Progress value={(row.qty / maxBuyerQty) * 100} tone="amber" />
                    </div>
                    <span className="w-12 shrink-0 text-right font-mono text-[10px] text-slate-400">
                      {formatQty(row.orders)} ord
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel
        className="reveal reveal-3 mt-3"
        eyebrow="05"
        title="Buyer query volume"
        subtitle={
          queries.isLoading
            ? "loading queries"
            : `Last 7 days by severity · forecast next week ≈ ${queryForecast} · ${criticalHighOpen} Critical/High open`
        }
        actions={
          <Link to="/support/queries" className="text-[11px] font-semibold text-accent hover:underline">
            Query inbox
          </Link>
        }
      >
        {queries.error ? (
          <ErrorNote error={queries.error} onRetry={() => void queries.refetch()} />
        ) : queryRows.length === 0 && !queries.isLoading ? (
          <EmptyState title="No buyer queries yet" hint="Portal and staff queries for the last 7 days will stack here by severity." />
        ) : (
          <div className="h-60">
            <Suspense fallback={<div className="h-full animate-pulse rounded-panel bg-[#f7f4ed]" />}>
              <QueryVolumeChart queries={queryRows} />
            </Suspense>
          </div>
        )}
      </Panel>

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Panel
          className="reveal reveal-3 xl:col-span-2"
          eyebrow="06"
          title="Stage completion"
          subtitle="Delivered vs ordered"
          actions={
            <Link to="/cut-to-pack" className="text-[11px] font-semibold text-accent hover:underline">
              Cut to pack
            </Link>
          }
        >
          {stages.stages.length === 0 ? (
            <EmptyState title="No stage rows loaded" hint="Upload the plan and stage ledgers to compare delivery." />
          ) : (
            <ul className="divide-y divide-[#efebe2]">
              {stages.stages.map((stage) => (
                <li key={stage.source} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                  <Link
                    to={`/stages/${stageSlug(stage.source)}`}
                    className="w-[104px] shrink-0 text-[12px] font-medium text-slate-700 hover:text-accent hover:underline"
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
                  <span className="w-16 text-right font-mono text-[10px] tabular-nums text-slate-500">
                    {formatQty(stage.delivered_qty)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel eyebrow="07" title="Cut to pack" subtitle="Master SKUs and stage mix">
          <div className="grid grid-cols-2 divide-x divide-y divide-line overflow-hidden rounded-lg border border-line">
            {[
              ["Orders", formatQty(stages.cut_to_pack.orders)],
              ["PO qty", formatQty(stages.cut_to_pack.ordered_qty)],
              ["Shipped", formatQty(stages.cut_to_pack.delivered_qty)],
              ["Done", formatPct(stages.cut_to_pack.completion_pct)],
            ].map(([label, value]) => (
              <div key={label} className="px-3 py-2.5">
                <p className="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-500">
                  {label}
                </p>
                <p className="num mt-0.5 text-[15px] font-semibold text-ink">{value}</p>
              </div>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {stages.cut_to_pack.process_mix.slice(0, 8).map((item) => (
              <span key={item.process} className="chip">
                {item.process} · {formatQty(item.skus)}
              </span>
            ))}
            {stages.cut_to_pack.process_mix.length === 0 ? (
              <span className="text-[11px] text-slate-500">No process mix loaded.</span>
            ) : null}
          </div>
        </Panel>
      </div>
    </>
  );
}
