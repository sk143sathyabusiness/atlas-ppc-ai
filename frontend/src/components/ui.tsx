import type { ReactNode } from "react";

import { formatPct } from "../lib/format";

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle ? <p className="mt-1 text-xs text-slate-500">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

const TONES = {
  default: "text-ink",
  good: "text-emerald-700",
  warn: "text-amber-700",
  bad: "text-rose-700",
} as const;

export function KpiCard({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: keyof typeof TONES;
}) {
  return (
    <div className="border border-line bg-white px-3 py-2.5 transition-[border-color,box-shadow] duration-200 ease-micro hover:border-slate-400 hover:shadow-card">
      <p className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
        {label}
      </p>
      <p className={`mt-0.5 font-mono text-xl font-semibold tabular-nums ${TONES[tone]}`}>
        {value}
      </p>
      {hint ? <p className="mt-0.5 text-[11px] text-slate-500">{hint}</p> : null}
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
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
}) {
  return (
    <section className={`border border-line bg-white ${className}`}>
      {title || actions ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
          <div className="flex flex-wrap items-baseline gap-2">
            {title ? (
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-700">
                {title}
              </h2>
            ) : null}
            {subtitle ? <p className="text-[11px] text-slate-500">{subtitle}</p> : null}
          </div>
          {actions}
        </div>
      ) : null}
      <div className={flush ? "" : "p-3"}>{children}</div>
    </section>
  );
}

const BAR_TONES = {
  brand: "bg-brand",
  amber: "bg-amber-500",
  good: "bg-emerald-600",
  bad: "bg-rose-600",
  slate: "bg-slate-400",
};

export function Progress({
  value,
  tone = "brand",
  showLabel = false,
}: {
  value: number;
  tone?: keyof typeof BAR_TONES;
  showLabel?: boolean;
}) {
  const width = Math.max(0, Math.min(100, value));
  return (
    <div className="flex items-center gap-2">
      <div className="h-1 w-full min-w-[50px] overflow-hidden bg-slate-200">
        <div
          className={`h-full transition-[width] duration-500 ease-micro ${BAR_TONES[tone]}`}
          style={{ width: `${width}%` }}
        />
      </div>
      {showLabel ? (
        <span className="w-8 shrink-0 text-right font-mono text-[11px] tabular-nums text-slate-500">
          {formatPct(width)}
        </span>
      ) : null}
    </div>
  );
}

const PILL_TONES = {
  neutral: "bg-slate-100 text-slate-600",
  good: "bg-emerald-50 text-emerald-700",
  warn: "bg-amber-50 text-amber-700",
  bad: "bg-rose-50 text-rose-700",
  info: "bg-sky-50 text-sky-700",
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
      className={`inline-flex items-center px-1.5 py-px text-[10px] font-semibold uppercase tracking-[0.05em] ${PILL_TONES[tone]}`}
    >
      {children}
    </span>
  );
}

/** No spinner: a motionless label keeps the console calm. */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="py-8 font-mono text-[11px] uppercase tracking-[0.1em] text-slate-400">
      {label}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const message =
    error instanceof Error
      ? error.message
      : typeof error === "string" && error
        ? error
        : "Something went wrong.";
  return (
    <div className="border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
      {message}
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="border border-dashed border-line px-4 py-8 text-center">
      <p className="text-sm font-medium text-slate-600">{title}</p>
      {hint ? <p className="mt-1 text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}

export function TableWrap({ children }: { children: ReactNode }) {
  return <div className="-mx-3 overflow-x-auto px-3">{children}</div>;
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
      {hint ? <span className="mt-0.5 block text-[10px] text-slate-500">{hint}</span> : null}
    </label>
  );
}
