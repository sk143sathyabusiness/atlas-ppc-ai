import { Link } from "react-router-dom";
import { useState, type CSSProperties } from "react";

import { CountUp } from "./motion";

/**
 * Signal board for the Overview page.
 *
 * Three concentric arcs (delivery, TNA, support) draw once from their own dash
 * gap, exactly like the completion ring. Nothing loops: the arcs settle on the
 * real score, and the alert count in the middle is the one aggregate the
 * Overview already computes. No fetch happens here — the page passes in the
 * numbers it has.
 */

type Tone = "good" | "warn" | "bad";

const STROKE: Record<Tone, string> = {
  good: "#2fa690",
  warn: "#e0a03a",
  bad: "#e2606f",
};

const TONE_TEXT: Record<Tone, string> = {
  good: "text-emerald-700",
  warn: "text-amber-700",
  bad: "text-rose-700",
};

const BADGE: Record<Tone, string> = {
  good: "border-emerald-200 bg-emerald-50 text-emerald-700",
  warn: "border-amber-200 bg-amber-50 text-amber-800",
  bad: "border-rose-200 bg-rose-50 text-rose-700",
};

const VERDICT: Record<Tone, string> = { good: "clear", warn: "watch", bad: "act" };

const RADII = [72, 56, 40];

function toneFor(score: number): Tone {
  if (score >= 80) return "good";
  if (score >= 55) return "warn";
  return "bad";
}

export interface OverviewAlertAnimationProps {
  hasData: boolean;
  orders: number;
  overdueOrders: number;
  dueIn7Days: number;
  openTasks: number;
  overdueTasks: number;
  criticalHighOpen: number;
  likelyMissed: number;
  portalCapOrder: string | null;
  portalCapCount: number;
  mailConfigured: boolean;
}

export default function OverviewAlertAnimation({
  hasData,
  orders,
  overdueOrders,
  dueIn7Days,
  openTasks,
  overdueTasks,
  criticalHighOpen,
  likelyMissed,
  portalCapOrder,
  portalCapCount,
  mailConfigured,
}: OverviewAlertAnimationProps) {
  // Hover or tap a signal row to trace its own arc; nothing moves on its own.
  const [active, setActive] = useState<number | null>(null);

  if (!hasData) {
    return (
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-paper p-4 shadow-card">
        <div className="min-w-0">
          <p className="kicker">Signal board</p>
          <p className="mt-1 text-[12.5px] text-slate-600">
            No score yet. The board reads the first workbook you load.
          </p>
        </div>
        <Link to="/uploads" className="btn-secondary">
          Load a workbook
        </Link>
      </section>
    );
  }

  // Delivery is the share of the book that has not passed ex-factory; TNA is the
  // share of open tasks that are not late. Support penalises open heavy queries,
  // queries past the 48h SLA and any order near the portal cap.
  const delivery = orders > 0 ? 100 - (overdueOrders / orders) * 100 : 100;
  const tna = openTasks > 0 ? 100 - (overdueTasks / openTasks) * 100 : 100;
  const supportPenalty = Math.min(
    100,
    criticalHighOpen * 8 + likelyMissed * 14 + (portalCapOrder ? 14 : 0),
  );
  const support = 100 - supportPenalty;

  const signals = [
    {
      label: "Delivery",
      score: delivery,
      detail: `${overdueOrders} past ex-factory · ${dueIn7Days} due in 7d`,
    },
    {
      label: "TNA",
      score: tna,
      detail: `${overdueTasks} late of ${openTasks} open`,
    },
    {
      label: "Support",
      score: support,
      detail: `${criticalHighOpen} Critical/High open · ${likelyMissed} past 48h`,
    },
  ].map((signal) => ({ ...signal, tone: toneFor(signal.score) }));

  const alerts = [
    overdueOrders > 0,
    overdueTasks > 0,
    criticalHighOpen > 0,
    likelyMissed > 0,
    portalCapOrder !== null,
    !mailConfigured,
  ].filter(Boolean).length;

  const worst: Tone =
    !mailConfigured || portalCapOrder !== null
      ? "bad"
      : toneFor(Math.min(delivery, tna, support));

  const summary = signals
    .map((signal) => `${signal.label} ${Math.round(signal.score)} percent`)
    .join(", ");

  return (
    <section className="rounded-panel border border-line bg-paper p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="kicker">Signal board</p>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.05em] ${BADGE[worst]}`}
        >
          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
          {alerts === 0 ? "all clear" : `${alerts} alert${alerts === 1 ? "" : "s"} open`}
        </span>
      </div>

      <div className="mt-3 grid items-center gap-5 sm:grid-cols-[168px_1fr]">
        <div
          className="relative mx-auto grid h-[168px] w-[168px] place-items-center"
          role="img"
          aria-label={`Score board. ${summary}. ${alerts} alerts open.`}
        >
          <svg viewBox="0 0 180 180" className="h-full w-full" aria-hidden>
            <g transform="rotate(-90 90 90)">
              {signals.map((signal, index) => {
                const radius = RADII[index];
                const circumference = 2 * Math.PI * radius;
                const value = Math.max(0, Math.min(100, signal.score));
                return (
                  <g key={signal.label}>
                    <circle
                      cx="90"
                      cy="90"
                      r={radius}
                      fill="none"
                      stroke="#e3f3ee"
                      strokeWidth="9"
                    />
                    <circle
                      cx="90"
                      cy="90"
                      r={radius}
                      fill="none"
                      stroke={STROKE[signal.tone]}
                      strokeWidth={active === index ? 12 : 9}
                      strokeLinecap="round"
                      strokeDasharray={circumference}
                      strokeDashoffset={circumference * (1 - value / 100)}
                      className="signal-arc"
                      style={
                        {
                          "--circ": circumference,
                          "--d": `${0.12 + index * 0.14}s`,
                          opacity: active === null || active === index ? 1 : 0.28,
                          transition: "opacity 180ms ease, stroke-width 180ms ease",
                        } as CSSProperties
                      }
                    />
                  </g>
                );
              })}
            </g>
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
            <p className="num text-[26px] font-semibold leading-none text-ink">
              <CountUp value={alerts} duration={700} delay={220} />
            </p>
            <p className="mt-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-500">
              alerts
            </p>
          </div>
        </div>

        <ul className="min-w-0 divide-y divide-[#e7f2ee]">
          {signals.map((signal, index) => (
            <li
              key={signal.label}
              onPointerEnter={() => setActive(index)}
              onPointerLeave={() => setActive(null)}
              className={`stagger-in flex items-start gap-3 rounded-lg px-1 py-2 transition-colors duration-200 first:pt-0 last:pb-0 ${
                active === index ? "bg-[#f2faf7]" : ""
              }`}
            >
              <span
                aria-hidden
                className="mt-[6px] h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: STROKE[signal.tone] }}
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-[12px] font-medium text-slate-700">{signal.label}</p>
                  <p className={`num text-[12px] font-semibold ${TONE_TEXT[signal.tone]}`}>
                    {Math.round(signal.score)}%
                  </p>
                </div>
                <p className="mt-0.5 truncate text-[10.5px] leading-relaxed text-slate-500">
                  {signal.detail}
                </p>
              </div>
              <span
                className={`w-8 shrink-0 text-right font-mono text-[9px] uppercase tracking-[0.08em] ${TONE_TEXT[signal.tone]}`}
              >
                {VERDICT[signal.tone]}
              </span>
            </li>
          ))}
        </ul>
      </div>

      {portalCapOrder ? (
        <p className="mt-3 border-t border-line pt-2.5 text-[10.5px] leading-relaxed text-slate-600">
          Order{" "}
          <span className="font-mono font-semibold text-slate-800">{portalCapOrder}</span> holds{" "}
          <span className="font-mono tabular-nums">{portalCapCount}</span> open queries, near the
          20-per-order cap.{" "}
          <Link to="/support/queries" className="font-semibold text-accent underline-offset-2 hover:underline">
            Open the query inbox
          </Link>
        </p>
      ) : null}
    </section>
  );
}
