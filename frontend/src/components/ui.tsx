import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { formatPct, formatQty } from "../lib/format";
import { CountUp } from "./motion";

/** The six steps every order walks through, in plain words. */
export type FlowStep = "data" | "orders" | "stages" | "tna" | "support" | "client";

const FLOW: { id: FlowStep; label: string; to: string; hint: string }[] = [
  { id: "data", label: "Data in", to: "/uploads", hint: "Upload the workbook" },
  { id: "orders", label: "Orders", to: "/orders", hint: "PO qty and ex-factory dates" },
  { id: "stages", label: "Stages", to: "/cut-to-pack", hint: "Yarn to cut-to-pack progress" },
  { id: "tna", label: "TNA", to: "/tna", hint: "Commitment dates and follow-ups" },
  { id: "support", label: "Support", to: "/support", hint: "Tickets and buyer queries" },
  { id: "client", label: "Client", to: "/client-view", hint: "What the buyer sees" },
];

/**
 * One rail that shows where the page sits in the order journey. Steps before
 * the current one read as done, the current one is filled, later ones wait.
 */
export function FlowStrip({ active }: { active?: FlowStep }) {
  const index = active ? FLOW.findIndex((step) => step.id === active) : -1;
  return (
    <nav aria-label="Order workflow" className="reveal -mx-1 overflow-x-auto">
      <ol className="flex min-w-max items-center gap-1.5 px-1">
        {FLOW.map((step, position) => {
          const done = position < index;
          const current = position === index;
          return (
            <li key={step.id} className="flex items-center gap-1.5">
              <Link
                to={step.to}
                aria-current={current ? "step" : undefined}
                title={step.hint}
                className={`flex min-w-[88px] flex-col justify-center rounded-tile border px-2.5 py-1.5 transition-[border-color,background-color,color] duration-200 ease-micro ${
                  current
                    ? "border-accent bg-accent text-white"
                    : done
                      ? "border-sea-200 bg-sea-50 text-sea-700 hover:border-sea-300 hover:bg-sea-100"
                      : "border-dashed border-line bg-white text-slate-500 hover:border-sea-300 hover:text-sea-700"
                }`}
              >
                <span
                  className={`font-mono text-[9px] tabular-nums ${
                    current ? "text-white/75" : done ? "text-sea-500" : "text-ink/35"
                  }`}
                >
                  {String(position + 1).padStart(2, "0")}
                </span>
                <span className="mt-0.5 text-[11.5px] font-semibold leading-none">
                  {step.label}
                </span>
              </Link>
              {position < FLOW.length - 1 ? (
                <span
                  aria-hidden
                  className={`h-px w-2.5 shrink-0 ${done ? "bg-sea-300" : "bg-[#d3e8e2]"}`}
                />
              ) : null}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function PageHeader({
  title,
  subtitle,
  eyebrow = "ATLAS / production control",
  actions,
  step,
  source,
}: {
  title: string;
  subtitle?: string;
  eyebrow?: string;
  actions?: ReactNode;
  /** Where this page sits in the order workflow. */
  step?: FlowStep;
  /** Plain words for the data behind the numbers. */
  source?: string;
}) {
  return (
    <div className="mb-5">
      <div className="reveal flex flex-wrap items-end justify-between gap-x-4 gap-y-3 border-b border-line pb-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span aria-hidden className="h-[2px] w-6 rounded-full bg-accent" />
            <p className="kicker">{eyebrow}</p>
          </div>
          <h1 className="mt-2 text-balance text-[24px] font-semibold leading-[1.08] tracking-[-0.03em] text-ink sm:text-[30px]">
            {title}
          </h1>
          {subtitle ? (
            <p className="mt-1.5 max-w-[65ch] text-pretty text-[13px] leading-relaxed text-slate-600">
              {subtitle}
            </p>
          ) : null}
          {source ? (
            <p className="mt-2 flex items-center gap-1.5 font-mono text-[10px] tracking-tight text-slate-500">
              <span aria-hidden className="h-1 w-1 rounded-full bg-accent/70" />
              data · {source}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {step ? (
        <div className="mt-3">
          <FlowStrip active={step} />
        </div>
      ) : null}
    </div>
  );
}

/** Label + value tiles for the plain facts of a page. */
export function FactGrid({
  items,
  className = "",
}: {
  items: { label: string; value: ReactNode; tone?: keyof typeof TONES }[];
  className?: string;
}) {
  return (
    <div
      className={`grid grid-cols-2 divide-x divide-y divide-line overflow-hidden rounded-tile border border-line bg-paper sm:grid-cols-4 ${className}`}
    >
      {items.map((item) => (
        <div key={item.label} className="px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500">
            {item.label}
          </p>
          <p
            className={`mt-0.5 truncate font-mono text-[15px] font-semibold tabular-nums ${
              TONES[item.tone ?? "default"]
            }`}
          >
            {item.value}
          </p>
        </div>
      ))}
    </div>
  );
}

const TONES = {
  default: "text-ink",
  good: "text-emerald-600",
  warn: "text-amber-600",
  bad: "text-rose-600",
} as const;

const DOT_TONES = {
  default: "bg-sea-500",
  good: "bg-emerald-500",
  warn: "bg-amber-500",
  bad: "bg-rose-500",
} as const;

const KPI_LINES = {
  default: "bg-sea-400",
  good: "bg-emerald-500",
  warn: "bg-amber-500",
  bad: "bg-rose-500",
} as const;

const METER_TONES = {
  default: "brand",
  good: "good",
  warn: "amber",
  bad: "bad",
} as const;

export function KpiCard({
  label,
  value,
  hint,
  tone = "default",
  count,
  format = formatQty,
  meter,
  delay = 0,
}: {
  label: string;
  value?: ReactNode;
  hint?: ReactNode;
  tone?: keyof typeof TONES;
  /** When set, the value counts up to this number on mount. */
  count?: number;
  format?: (value: number) => string;
  /** Optional 0-100 share, drawn as a hairline meter under the hint. */
  meter?: number;
  delay?: number;
}) {
  return (
    <div className="relative overflow-hidden rounded-panel border border-line bg-paper px-4 py-3.5 shadow-card transition-colors duration-200 ease-micro hover:border-sea-300">
      <span aria-hidden className={`absolute inset-y-0 left-0 w-[3px] ${KPI_LINES[tone]}`} />
      <div className="flex items-center justify-between gap-2">
        <p className="text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-500">
          {label}
        </p>
        <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${DOT_TONES[tone]}`} />
      </div>
      <p className={`mt-1.5 font-mono text-[28px] leading-none tracking-tight tabular-nums ${TONES[tone]}`}>
        {typeof count === "number" ? (
          <CountUp value={count} format={format} delay={delay + 90} />
        ) : (
          value
        )}
      </p>
      {hint ? (
        <p className="mt-1.5 truncate text-[11px] leading-snug text-slate-500">{hint}</p>
      ) : null}
      {typeof meter === "number" ? (
        <div className="mt-3">
          <Progress value={meter} tone={METER_TONES[tone]} delay={delay + 140} />
        </div>
      ) : null}
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
  flush = false,
  eyebrow,
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
  eyebrow?: string;
}) {
  return (
    <section className={`card overflow-hidden ${className}`}>
      {title || actions ? (
        <div className="panel-head">
          <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
            {eyebrow ? (
              <span className="font-mono text-[10px] tabular-nums text-slate-400">
                {eyebrow}
              </span>
            ) : null}
            {title ? (
              <h2 className="text-balance text-[13px] font-semibold tracking-tight text-ink">
                {title}
              </h2>
            ) : null}
            {subtitle ? <p className="text-[11px] text-slate-500">{subtitle}</p> : null}
          </div>
          {actions}
        </div>
      ) : null}
      <div className={flush ? "" : "p-4"}>{children}</div>
    </section>
  );
}

const BAR_TONES = {
  brand: "bg-accent-grad",
  amber: "bg-amber-grad",
  good: "bg-emerald-grad",
  bad: "bg-rose-500",
  slate: "bg-slate-400",
};

export function Progress({
  value,
  tone = "brand",
  showLabel = false,
  delay = 0,
}: {
  value: number;
  tone?: keyof typeof BAR_TONES;
  showLabel?: boolean;
  /** Milliseconds to hold before the fill grows in. */
  delay?: number;
}) {
  const width = Math.max(0, Math.min(100, value));
  // Grow from zero on first paint, then keep transitioning on value changes.
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const frame = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(frame);
  }, []);

  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-full min-w-[50px] overflow-hidden rounded-full bg-sea-100">
        <div
          className={`h-full w-full origin-left rounded-full ${BAR_TONES[tone]}`}
          style={{
            transform: `scaleX(${ready ? width / 100 : 0})`,
            transitionProperty: "transform",
            transitionDuration: "700ms",
            transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
            transitionDelay: `${delay}ms`,
          }}
        />
      </div>
      {showLabel ? (
        <span className="w-9 shrink-0 text-right font-mono text-[11px] tabular-nums text-slate-500">
          {formatPct(width)}
        </span>
      ) : null}
    </div>
  );
}

const PILL_TONES = {
  neutral: "border-line bg-white text-ink/60",
  good: "border-emerald-200 bg-emerald-50 text-emerald-700",
  warn: "border-amber-200 bg-amber-50 text-amber-800",
  bad: "border-rose-200 bg-rose-50 text-rose-700",
  info: "border-sky-200 bg-sky-50 text-sky-700",
};

export function Pill({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: keyof typeof PILL_TONES;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.05em] ${PILL_TONES[tone]}`}
    >
      {children}
    </span>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden />;
}

/** Matches the Overview grid so the swap never shifts layout. */
export function PageSkeleton() {
  return (
    <div className="animate-fade-up" aria-busy="true" aria-label="Loading workspace">
      <div className="mb-6 border-b border-line pb-4">
        <Skeleton className="h-3 w-40" />
        <Skeleton className="mt-3 h-8 w-64" />
        <Skeleton className="mt-3 h-3 w-80 max-w-full" />
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <Skeleton key={index} className="h-[92px] rounded-panel" />
        ))}
      </div>
      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Skeleton className="h-72 rounded-panel xl:col-span-2" />
        <Skeleton className="h-72 rounded-panel" />
      </div>
      <div className="mt-3 grid gap-3 xl:grid-cols-2">
        <Skeleton className="h-56 rounded-panel" />
        <Skeleton className="h-56 rounded-panel" />
      </div>
    </div>
  );
}

/** Kept for pages that still render a plain loading state. */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="py-10" aria-busy="true" aria-label={label}>
      <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.12em] text-slate-400">
        <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden />
        {label}
      </div>
      <div className="mt-4 grid gap-2">
        <Skeleton className="h-16" />
        <Skeleton className="h-16" />
      </div>
    </div>
  );
}

export function ErrorNote({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const message =
    error instanceof Error
      ? error.message
      : typeof error === "string" && error
        ? error
        : "Something went wrong.";
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-panel border border-rose-200 bg-rose-50/80 px-4 py-3 text-xs leading-relaxed text-rose-700"
    >
      <span
        aria-hidden
        className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-500"
      />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">Could not load this view</p>
        <p className="mt-0.5 break-words text-rose-600">{message}</p>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-rose-700 transition-colors hover:bg-rose-100"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}

const ALERT_TONES = {
  warn: "border-amber-200 bg-amber-50/80 text-amber-800",
  bad: "border-rose-200 bg-rose-50/80 text-rose-700",
  good: "border-emerald-200 bg-emerald-50/80 text-emerald-800",
  info: "border-sky-200 bg-sky-50/80 text-sky-800",
} as const;

const ALERT_DOTS = {
  warn: "bg-amber-500",
  bad: "bg-rose-500",
  good: "bg-emerald-500",
  info: "bg-sky-500",
} as const;

export function AlertBanner({
  tone = "warn",
  title,
  children,
}: {
  tone?: keyof typeof ALERT_TONES;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div
      role="status"
      className={`flex items-start gap-2.5 rounded-panel border px-4 py-3 text-xs leading-relaxed ${ALERT_TONES[tone]}`}
    >
      <span aria-hidden className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${ALERT_DOTS[tone]}`} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        {children ? <p className="mt-0.5 opacity-90">{children}</p> : null}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  /** One clear next step; an empty state without an action is a dead end. */
  action?: ReactNode;
}) {
  return (
    <div className="rounded-panel border border-dashed border-sea-200 bg-sea-50/60 px-5 py-9 text-center">
      <span aria-hidden className="mx-auto mb-3 block h-1 w-10 rounded-full bg-sea-300" />
      <p className="text-balance text-sm font-semibold text-slate-700">{title}</p>
      {hint ? (
        <p className="mx-auto mt-1 max-w-[46ch] text-pretty text-xs leading-relaxed text-slate-500">
          {hint}
        </p>
      ) : null}
      {action ? <div className="mt-3 flex justify-center">{action}</div> : null}
    </div>
  );
}

/** Centered dialog shell: Escape closes, backdrop click closes, focus returns on close. */
export function Modal({
  labelledBy,
  onClose,
  className = "max-w-2xl",
  children,
}: {
  labelledBy: string;
  onClose: () => void;
  className?: string;
  children: ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      previous?.focus?.();
    };
  }, []);

  return (
    <div
      className="fixed inset-0 z-modal grid place-items-center bg-ink/40 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={`flex max-h-[90dvh] w-full flex-col overflow-hidden rounded-panel border border-line bg-paper shadow-card outline-none ${className}`}
      >
        {children}
      </div>
    </div>
  );
}

export function TableWrap({ children }: { children: ReactNode }) {
  return <div className="-mx-4 overflow-x-auto px-4">{children}</div>;
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-[10px] leading-relaxed text-slate-500">{hint}</span> : null}
    </label>
  );
}

export function RefreshButton({ onRefresh }: { onRefresh: () => void }) {
  return (
    <button
      type="button"
      onClick={() => void onRefresh()}
      className="flex items-center gap-1 rounded-lg border border-line bg-paper px-2.5 py-1.5 text-[11px] font-semibold text-ink/60 transition-colors duration-200 hover:border-sea-300 hover:text-accent"
      aria-label="Refresh data"
    >
      <svg
        width="13"
        height="13"
        viewBox="0 0 13 13"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="shrink-0"
      >
        <path d="M11.5 6.5a5 5 0 1 1-5-5v3.5h-3.5" />
      </svg>
      Refresh
    </button>
  );
}
