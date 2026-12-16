import { Link } from "react-router-dom";
import { lazy, Suspense, useEffect, useState, type CSSProperties } from "react";

import { useDashboard, useMailHealth, useQueries } from "../api/hooks";
import { useRole } from "../auth/RoleContext";
import { CountUp } from "../components/motion";
import OverviewAlertAnimation from "../components/OverviewAlertAnimation";
import {
  AlertBanner,
  EmptyState,
  ErrorNote,
  FlowStrip,
  KpiCard,
  Panel,
  PageSkeleton,
  Pill,
  Progress,
  RefreshButton,
} from "../components/ui";
import { formatDate, formatPct, formatQty, stageLabel, stageSlug } from "../lib/format";
import { forecastNextWeek, queryPrediction, worstPortalOrder } from "../lib/insights";
import type { TrendPoint } from "../lib/types";

import type { TrendMetric } from "./OverviewTrendChart";

const OverviewTrendChart = lazy(() => import("./OverviewTrendChart"));
const QueryVolumeChart = lazy(() => import("./QueryVolumeChart"));

/** Stagger helper: writes the --d custom property the CSS entrance reads. */
function stagger(ms: number): CSSProperties {
  return { "--d": `${ms}ms` } as CSSProperties;
}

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

/**
 * Completion dial. The arc is a real stroked circle that draws itself once, so
 * the value reads as a measured sweep instead of a painted static ring.
 */
function Ring({ pct }: { pct: number }) {
  const value = Math.max(0, Math.min(100, pct));
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - value / 100);
  const stroke = value >= 75 ? "#10b981" : value >= 40 ? "#f59e0b" : "#f43f5e";

  return (
    <div
      className="relative grid h-[136px] w-[136px] shrink-0 place-items-center"
      role="img"
      aria-label={`${formatPct(value)} of PO quantity shipped`}
    >
      <svg viewBox="0 0 128 128" className="h-full w-full -rotate-90">
        <circle cx="64" cy="64" r={radius} fill="none" stroke="#ece8fb" strokeWidth="7" />
        <circle
          cx="64"
          cy="64"
          r={radius}
          fill="none"
          stroke={stroke}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          className="ring-arc"
          style={{ "--circ": circumference } as CSSProperties}
        />
      </svg>
      <div className="absolute inset-[13px] flex flex-col items-center justify-center rounded-full bg-paper text-center shadow-[inset_0_1px_0_rgba(255,255,255,0.9)]">
        <p className="font-mono text-[24px] font-semibold leading-none tracking-tight tabular-nums text-ink">
          <CountUp value={value} format={formatPct} duration={1150} delay={140} />
        </p>
        <p className="mt-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-500">
          shipped
        </p>
      </div>
    </div>
  );
}

/** On-time versus late, as one bar that fills from the left on mount. */
function SplitMeter({ onTrack, late, orders }: { onTrack: number; late: number; orders: number }) {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const frame = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(frame);
  }, []);

  const total = Math.max(orders, 1);
  const onPct = (onTrack / total) * 100;
  const latePct = (late / total) * 100;

  return (
    <div className="mt-3.5">
      <div className="flex items-baseline justify-between gap-2 text-[10px] uppercase tracking-[0.08em] text-slate-500">
        <span>Inside ex-factory</span>
        <span className="font-mono normal-case tracking-normal text-slate-500">
          {formatQty(onTrack)} / {formatQty(orders)}
        </span>
      </div>
      <div className="mt-1.5 flex h-1.5 gap-px overflow-hidden rounded-full bg-[#ece8fb]">
        <span
          aria-hidden
          className="h-full origin-left rounded-full bg-emerald-600"
          style={{
            width: `${onPct}%`,
            transform: `scaleX(${ready ? 1 : 0})`,
            transition: "transform 750ms cubic-bezier(0.16, 1, 0.3, 1) 60ms",
          }}
        />
        <span
          aria-hidden
          className="h-full origin-left rounded-full bg-rose-500"
          style={{
            width: `${latePct}%`,
            transform: `scaleX(${ready ? 1 : 0})`,
            transition: "transform 750ms cubic-bezier(0.16, 1, 0.3, 1) 160ms",
          }}
        />
      </div>
    </div>
  );
}

/** Weekly PO load drawn from the same trend the bar chart uses. */
function LoadSparkline({ trend }: { trend: TrendPoint[] }) {
  const points = trend.slice(0, 8);
  if (points.length < 2) return null;

  const width = 280;
  const height = 46;
  const max = Math.max(...points.map((point) => point.qty), 1);
  const step = width / (points.length - 1);
  const coords = points.map((point, index) => ({
    week: point.week,
    overdue: point.overdue,
    x: index * step,
    y: height - 4 - (point.qty / max) * (height - 12),
  }));
  const line = coords
    .map((coord, index) => `${index === 0 ? "M" : "L"}${coord.x.toFixed(1)},${coord.y.toFixed(1)}`)
    .join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className="mt-3 h-11 w-full"
      role="img"
      aria-label="PO quantity by ex-factory week"
    >
      <path d={area} fill="#6d4aff" fillOpacity="0.14" className="spark-area" />
      <path
        d={line}
        fill="none"
        stroke="#6d4aff"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        pathLength={1}
        vectorEffect="non-scaling-stroke"
        className="spark-path"
      />
      {coords
        .filter((coord) => coord.overdue)
        .map((coord) => (
          <circle
            key={coord.week}
            cx={coord.x}
            cy={coord.y}
            r="2.2"
            fill="#f43f5e"
            vectorEffect="non-scaling-stroke"
            className="spark-area"
          />
        ))}
    </svg>
  );
}

function ActionRow({
  to,
  index,
  title,
  detail,
  urgent = false,
}: {
  to: string;
  index: number;
  title: string;
  detail: string;
  urgent?: boolean;
}) {
  return (
    <Link
      to={to}
      style={stagger(index * 60)}
      className="group/action stagger-in relative -mx-2 flex items-start gap-3 rounded-lg px-2 py-2.5 transition-colors duration-200 hover:bg-[#f5f2ff]"
    >
      <span className="mt-[3px] w-4 shrink-0 font-mono text-[10px] tabular-nums text-slate-400 transition-colors duration-200 group-hover/action:text-accent">
        {String(index + 1).padStart(2, "0")}
      </span>
      <span
        aria-hidden
        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
          urgent ? "bg-rose-500 ring-2 ring-rose-500/15" : "bg-accent ring-2 ring-accent/15"
        }`}
      />
      <span className="min-w-0 flex-1">
        <span className="block text-[12.5px] font-medium leading-snug text-slate-800">{title}</span>
        <span className="mt-0.5 block text-[11px] leading-relaxed text-slate-500">{detail}</span>
      </span>
      <span className="mt-0.5 text-slate-400 transition-colors duration-200 group-hover/action:text-accent">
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
  const { sections, writable } = useRole();
  const canTna = sections.includes("tna");
  const canData = sections.includes("data") && writable;

  // View state only: these reshape what is already on the page, no refetch.
  const [trendMetric, setTrendMetric] = useState<TrendMetric>("qty");
  const [watchFilter, setWatchFilter] = useState<"all" | "late" | "soon">("all");
  const [watchBuyer, setWatchBuyer] = useState("all");
  const [openStage, setOpenStage] = useState<string | null>(null);

  if (dashboard.isLoading) return <PageSkeleton />;
  if (dashboard.error)
    return <ErrorNote error={dashboard.error} onRetry={() => void dashboard.refetch()} />;

  const payload = dashboard.data;
  if (!payload) return null;

  const { overview: data, stages, trend, buyers, watchlist } = payload;
  const upload = data.last_upload;
  const maxBuyerQty = Math.max(...buyers.map((row) => row.qty), 1);
  const hasData = data.orders > 0 || data.po_qty > 0;

  // The attention table filters on data it already holds.
  const watchBuyers = Array.from(
    new Set(watchlist.map((row) => row.buyer).filter(Boolean)),
  ).sort((a, b) => a.localeCompare(b));
  const watchFilters = [
    { id: "all" as const, label: "All", count: watchlist.length },
    { id: "late" as const, label: "Late", count: watchlist.filter((row) => row.overdue).length },
    {
      id: "soon" as const,
      label: "Due ≤7d",
      count: watchlist.filter((row) => !row.overdue && row.days_left <= 7).length,
    },
  ];
  const visibleWatch = watchlist.filter((row) => {
    if (watchBuyer !== "all" && row.buyer !== watchBuyer) return false;
    if (watchFilter === "late") return row.overdue;
    if (watchFilter === "soon") return !row.overdue && row.days_left <= 7;
    return true;
  });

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
  const likelyMissed = queryRows.filter((row) => queryPrediction(row)?.tone === "bad").length;
  const portalCapOrder = worstPortalOrder(queryRows);

  const share = (part: number, whole: number) => (whole > 0 ? (part / whole) * 100 : 0);
  const actions = [
    data.overdue_orders > 0
      ? {
          to: "/orders",
          urgent: true,
          title: `Recover ${formatQty(data.overdue_orders)} overdue orders`,
          detail: "Ex-factory has passed while balance is still open.",
        }
      : null,
    data.due_in_7_days > 0
      ? {
          to: "/orders",
          urgent: false,
          title: `Confirm capacity for ${formatQty(data.due_in_7_days)} orders`,
          detail: "Ex-factory inside the next seven days.",
        }
      : null,
    data.overdue_tasks > 0
      ? {
          to: "/tna",
          urgent: true,
          title: `Clear ${formatQty(data.overdue_tasks)} late TNA tasks`,
          detail: `${formatQty(data.open_tasks)} tasks open across the workspace.`,
        }
      : null,
    weakest && weakest.pct < 100
      ? {
          to: `/stages/${stageSlug(weakest.source)}`,
          urgent: false,
          title: `Push ${stageLabel(weakest.source)} to commitment`,
          detail: `Weakest stage on the book at ${formatPct(weakest.pct)} delivered.`,
        }
      : null,
  ].filter((row): row is { to: string; urgent: boolean; title: string; detail: string } => row !== null);

  return (
    <>
      {mailHealth.data && !mailHealth.data.smtp_configured ? (
        <div className="mb-4">
          <AlertBanner tone="warn" title="Outbound mail not configured">
            Notifications from Support will be logged as skipped until the Gmail client id, secret and refresh token are set on the API.
            {" "}
            <Link to="/support" className="font-semibold underline underline-offset-2">
              Open Support
            </Link>
          </AlertBanner>
        </div>
      ) : null}

      <section className="reveal grid items-start gap-6 border-b border-line pb-7 xl:grid-cols-[1.35fr_0.65fr]">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <span
              aria-hidden
              className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-600 ring-2 ring-emerald-600/20"
            />
            <p className="kicker">
              Live order book ·{" "}
              <span className="font-mono normal-case tracking-normal text-slate-400">
                {new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short" })}
              </span>
            </p>
          </div>

          <h1 className="mt-3 max-w-[19ch] text-balance text-[34px] font-semibold leading-[0.94] tracking-[-0.04em] text-ink sm:text-[46px]">
            <span className="line-mask">
              <span style={stagger(60)}>Shipments, stages</span>
            </span>
            <span className="line-mask">
              <span style={stagger(160)} className="text-grad">
                and slippage.
              </span>
            </span>
          </h1>

          <p className="mt-3.5 max-w-[58ch] text-[13.5px] leading-relaxed text-slate-600">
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
            {canTna && writable ? (
              <Link to="/tna" className="btn-secondary">
                Raise TNA
              </Link>
            ) : null}
            {canData ? (
              <Link to="/uploads" className="btn-ghost">
                Data in
              </Link>
            ) : null}
            <RefreshButton onRefresh={() => void dashboard.refetch()} />
          </div>

          <p className="mt-5 font-mono text-[10.5px] tracking-tight text-slate-500">
            {upload
              ? `last ingest · ${upload.file_name} · ${formatDate(upload.created_at)}`
              : "no ingest recorded · upload an excel plan to begin"}
          </p>
        </div>

        <div className="glass relative overflow-hidden rounded-panel border border-line p-4 shadow-lift">
          <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] bg-accent-grad" />
          <div
            aria-hidden
            className="pointer-events-none absolute -right-10 -top-12 h-32 w-32 rounded-full bg-violet-400/20 blur-3xl"
          />
          <div className="relative flex items-center justify-between gap-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-violet-700">
              Position today
            </p>
            <Pill tone={data.overdue_orders > 0 ? "bad" : hasData ? "good" : "neutral"}>
              {data.overdue_orders > 0 ? `${formatQty(data.overdue_orders)} late` : hasData ? "on schedule" : "no data"}
            </Pill>
          </div>

          <div className="mt-4 flex items-center gap-5">
            <Ring pct={data.completion_pct} />
            <div className="min-w-0 flex-1">
              <div className="ledger stagger-in" style={stagger(80)}>
                <span className="text-[11px] text-slate-500">PO qty</span>
                <span className="num font-semibold text-ink">
                  <CountUp value={data.po_qty} format={formatQty} delay={180} />
                </span>
              </div>
              <div className="ledger stagger-in" style={stagger(140)}>
                <span className="text-[11px] text-slate-500">Shipped</span>
                <span className="num font-semibold text-emerald-700">
                  <CountUp value={data.shipped_qty} format={formatQty} delay={240} />
                </span>
              </div>
              <div className="ledger stagger-in" style={stagger(200)}>
                <span className="text-[11px] text-slate-500">Balance</span>
                <span className="num font-semibold text-amber-700">
                  <CountUp value={data.balance_qty} format={formatQty} delay={300} />
                </span>
              </div>
            </div>
          </div>

          <SplitMeter onTrack={onTrack} late={data.overdue_orders} orders={data.orders} />

          <div className="stagger-in" style={stagger(320)}>
            <LoadSparkline trend={trend} />
          </div>

          <div className="mt-2 grid grid-cols-2 divide-x divide-line border-t border-line pt-3">
            <div className="pr-3">
              <p className="text-[10px] uppercase tracking-[0.08em] text-slate-500">Due in 7 days</p>
              <p className="num mt-0.5 text-lg font-semibold text-amber-700">
                <CountUp value={data.due_in_7_days} format={formatQty} delay={360} />
              </p>
            </div>
            <div className="pl-3">
              <p className="text-[10px] uppercase tracking-[0.08em] text-slate-500">Late TNA</p>
              <p className="num mt-0.5 text-lg font-semibold text-rose-700">
                <CountUp value={data.overdue_tasks} format={formatQty} delay={420} />
              </p>
            </div>
          </div>
        </div>
      </section>

      <div className="reveal reveal-1 mt-6">
        <FlowStrip />
      </div>

      <div className="reveal reveal-1 mt-3">
        <OverviewAlertAnimation
          hasData={hasData}
          orders={data.orders}
          overdueOrders={data.overdue_orders}
          dueIn7Days={data.due_in_7_days}
          openTasks={data.open_tasks}
          overdueTasks={data.overdue_tasks}
          criticalHighOpen={criticalHighOpen}
          likelyMissed={likelyMissed}
          portalCapOrder={portalCapOrder?.order ?? null}
          portalCapCount={portalCapOrder?.count ?? 0}
          mailConfigured={mailHealth.data?.smtp_configured ?? true}
        />
      </div>

      <div className="reveal reveal-1 mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Orders on book"
          count={data.orders}
          hint={`${formatQty(data.designs)} designs · ${formatQty(data.skus)} SKUs`}
          meter={share(onTrack, data.orders)}
          delay={0}
        />
        <KpiCard
          label="Due within 7 days"
          count={data.due_in_7_days}
          hint="still carrying balance"
          tone={data.due_in_7_days > 0 ? "warn" : "default"}
          meter={share(data.due_in_7_days, data.orders)}
          delay={70}
        />
        <KpiCard
          label="Past ex-factory"
          count={data.overdue_orders}
          hint={data.overdue_orders > 0 ? "needs a recovery date" : "none late"}
          tone={data.overdue_orders > 0 ? "bad" : "good"}
          meter={share(data.overdue_orders, data.orders)}
          delay={140}
        />
        <KpiCard
          label="Late TNA"
          count={data.overdue_tasks}
          hint={`${formatQty(data.open_tasks)} tasks still open`}
          tone={data.overdue_tasks > 0 ? "bad" : "default"}
          meter={share(data.overdue_tasks, data.open_tasks)}
          delay={210}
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
            <div className="flex items-center gap-3">
              <span className="font-mono text-[10px] tabular-nums text-slate-400">
                {formatQty(visibleWatch.length)} of {formatQty(watchlist.length)} rows
              </span>
              <Link to="/orders" className="text-[11px] font-semibold text-accent hover:underline">
                All orders
              </Link>
            </div>
          }
        >
          {watchlist.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="Nothing waiting on a date"
                hint="Load a workbook with ex-factory dates and the eight most urgent orders land here."
                action={
                  <Link to="/uploads" className="btn-secondary mt-3">
                    Load a workbook
                  </Link>
                }
              />
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
                <div className="seg" role="group" aria-label="Filter orders by timing">
                  {watchFilters.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      aria-pressed={watchFilter === item.id}
                      onClick={() => setWatchFilter(item.id)}
                      className="seg-btn"
                    >
                      {item.label}
                      <span className="ml-1 font-mono text-[9px] tabular-nums text-slate-400">
                        {item.count}
                      </span>
                    </button>
                  ))}
                </div>
                <label className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500">
                  Buyer
                  <select
                    value={watchBuyer}
                    onChange={(event) => setWatchBuyer(event.target.value)}
                    className="max-w-[150px] rounded-md border border-line bg-white px-1.5 py-1 text-[11px] font-medium normal-case tracking-normal text-slate-700 outline-none transition-colors duration-200 focus:border-[#8f7bff]"
                  >
                    <option value="all">All buyers</option>
                    {watchBuyers.map((buyer) => (
                      <option key={buyer} value={buyer}>
                        {buyer}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {visibleWatch.length === 0 ? (
                <div className="p-4">
                  <EmptyState
                    title="No order in this filter"
                    hint="Clear the filter to see the full attention list again."
                    action={
                      <button
                        type="button"
                        className="btn-secondary mt-3"
                        onClick={() => {
                          setWatchFilter("all");
                          setWatchBuyer("all");
                        }}
                      >
                        Clear filters
                      </button>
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
                        <th className="text-right">Balance</th>
                        <th className="w-28">Done</th>
                        <th className="text-right">Timing</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleWatch.map((row, index) => (
                        <tr key={row.order_key} className="stagger-in" style={stagger(index * 45)}>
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
                            <Progress value={row.completion_pct} showLabel delay={180 + index * 45} />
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
            </>
          )}
        </Panel>

        <Panel
          className="reveal reveal-3"
          eyebrow="02"
          title="Act next"
          subtitle="Ranked by what breaks first"
        >
          <div className="divide-y divide-[#f0eef9]">
            {actions.length > 0 ? (
              actions.map((action, index) => (
                <ActionRow
                  key={action.title}
                  to={action.to}
                  index={index}
                  urgent={action.urgent}
                  title={action.title}
                  detail={action.detail}
                />
              ))
            ) : (
              <p className="py-3 text-xs leading-relaxed text-slate-500">
                Nothing urgent. Load a workbook to wake the workspace up.
              </p>
            )}
          </div>
          <Link
            to="/workflow"
            className="mt-3 flex items-center justify-between rounded-lg border border-line bg-[#f7f5ff] px-3 py-2 text-[11px] font-semibold text-slate-700 transition-colors duration-200 hover:border-[#c4b5fd] hover:text-ink"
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
          subtitle={trendMetric === "qty" ? "PO qty by ex-factory week" : "Orders by ex-factory week"}
          actions={
            <div className="seg" role="group" aria-label="Delivery load metric">
              {([
                { id: "qty", label: "PO qty" },
                { id: "orders", label: "Orders" },
              ] as const).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={trendMetric === item.id}
                  onClick={() => setTrendMetric(item.id)}
                  className="seg-btn"
                >
                  {item.label}
                </button>
              ))}
            </div>
          }
        >
          {trend.length === 0 ? (
            <EmptyState title="No delivery weeks yet" hint="Dates from the order book build this chart." />
          ) : (
            <div className="h-60">
              <Suspense fallback={<div className="h-full animate-pulse rounded-panel bg-[#f5f2ff]" />}>
                <OverviewTrendChart trend={trend} metric={trendMetric} />
              </Suspense>
            </div>
          )}
        </Panel>

        <Panel eyebrow="04" title="Top buyers" subtitle="Share of PO qty · tap one to filter">
          {buyers.length === 0 ? (
            <EmptyState title="No buyers yet" />
          ) : (
            <ul className="divide-y divide-[#f0eef9]">
              {buyers.slice(0, 6).map((row, index) => (
                <li
                  key={row.buyer}
                  className="stagger-in py-1 first:pt-0 last:pb-0"
                  style={stagger(index * 55)}
                >
                  <button
                    type="button"
                    aria-pressed={watchBuyer === row.buyer}
                    title={watchBuyer === row.buyer ? "Clear this buyer filter" : "Filter attention list by this buyer"}
                    onClick={() => setWatchBuyer(watchBuyer === row.buyer ? "all" : row.buyer)}
                    className={`group/buyer w-full rounded-lg px-1.5 py-1.5 text-left transition-colors duration-200 ease-micro ${
                      watchBuyer === row.buyer ? "bg-[#f5f2ff]" : "hover:bg-[#f5f2ff]"
                    }`}
                  >
                    <span className="flex items-baseline justify-between gap-2">
                      <span className="min-w-0 truncate text-[12.5px] font-medium text-slate-800">
                        <span className="mr-2 font-mono text-[10px] tabular-nums text-slate-400">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        {row.buyer || "-"}
                      </span>
                      <span className="num shrink-0 font-semibold text-ink">
                        {formatQty(row.qty)}
                      </span>
                    </span>
                    <span className="mt-1.5 flex items-center gap-2">
                      <span className="flex-1">
                        <Progress
                          value={(row.qty / maxBuyerQty) * 100}
                          tone="amber"
                          delay={120 + index * 55}
                        />
                      </span>
                      <span className="w-12 shrink-0 text-right font-mono text-[10px] text-slate-400">
                        {formatQty(row.orders)} ord
                      </span>
                    </span>
                  </button>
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
            <Suspense fallback={<div className="h-full animate-pulse rounded-panel bg-[#f5f2ff]" />}>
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
            <ul className="divide-y divide-[#f0eef9]">
              {stages.stages.map((stage, index) => {
                const open = openStage === stage.source;
                return (
                  <li key={stage.source} className="stagger-in py-1 first:pt-0 last:pb-0" style={stagger(index * 55)}>
                    <button
                      type="button"
                      aria-expanded={open}
                      onClick={() => setOpenStage(open ? null : stage.source)}
                      className={`group/stage flex w-full items-center gap-3 rounded-lg px-1.5 py-1.5 text-left transition-colors duration-200 ease-micro ${
                        open ? "bg-[#f5f2ff]" : "hover:bg-[#f5f2ff]"
                      }`}
                    >
                      <span className="w-[104px] shrink-0 text-[12px] font-medium text-slate-700 group-hover/stage:text-accent">
                        {stageLabel(stage.source)}
                      </span>
                      <span className="flex-1">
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
                          delay={100 + index * 55}
                        />
                      </span>
                      <span className="w-16 shrink-0 text-right font-mono text-[10px] tabular-nums text-slate-500">
                        {formatQty(stage.delivered_qty)}
                      </span>
                      <svg
                        aria-hidden
                        width="10"
                        height="10"
                        viewBox="0 0 10 10"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.4"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        className={`shrink-0 text-slate-400 transition-transform duration-200 ease-micro ${
                          open ? "rotate-90" : ""
                        }`}
                      >
                        <path d="M3 1.5 7 5l-4 3.5" />
                      </svg>
                    </button>
                    {open ? (
                      <div className="mb-1.5 ml-1.5 grid grid-cols-2 gap-x-4 gap-y-1 rounded-lg border border-line bg-[#f7f5ff] px-3 py-2 sm:grid-cols-4">
                        {[
                          ["Ordered", formatQty(stage.ordered_qty)],
                          ["Delivered", formatQty(stage.delivered_qty)],
                          ["Balance", formatQty(stage.balance_qty)],
                          ["Rows", formatQty(stage.rows)],
                        ].map(([label, value]) => (
                          <div key={label}>
                            <p className="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-500">
                              {label}
                            </p>
                            <p className="num mt-0.5 font-semibold text-ink">{value}</p>
                          </div>
                        ))}
                        <Link
                          to={`/stages/${stageSlug(stage.source)}`}
                          className="col-span-2 inline-flex items-center gap-1.5 text-[11px] font-semibold text-accent hover:underline sm:col-span-4"
                        >
                          Open {stageLabel(stage.source)} view
                          <Arrow />
                        </Link>
                      </div>
                    ) : null}
                  </li>
                );
              })}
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
            ].map(([label, value], index) => (
              <div
                key={label}
                className="group/tile px-3 py-2.5 transition-colors duration-200 hover:bg-[#f7f5ff]"
                style={stagger(index * 60)}
              >
                <p className="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-500">
                  {label}
                </p>
                <p className="num mt-0.5 text-[15px] font-semibold text-ink">{value}</p>
              </div>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {stages.cut_to_pack.process_mix.slice(0, 8).map((item) => (
              <span
                key={item.process}
                className="chip transition-[border-color,color] duration-200 hover:border-accent/50 hover:text-accent"
              >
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
