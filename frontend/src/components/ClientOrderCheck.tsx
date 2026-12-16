import { useEffect, useState, type CSSProperties, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { usePortalAccess, usePortalSession, usePortalSessionOrder } from "../api/hooks";
import { formatDate, formatPct, formatQty, stageLabel } from "../lib/format";
import { daysUntil } from "../lib/insights";
import { clearPortalToken, loadPortalToken, savePortalToken } from "../lib/portalSession";
import type { OrderDetail, PortalOrderRow, QueryRow } from "../lib/types";
import { CountUp } from "./motion";
import { Pill, Progress } from "./ui";

/**
 * Client order check for the login page.
 *
 * A buyer proves a PO plus the registered email (backend `POST /api/portal/access`)
 * and gets a 7-day session token. Everything below renders from that token, so
 * no staff account is needed. Graphs use the existing draw-once CSS utilities.
 */

const RING_RADIUS = 46;

function OrderRing({ pct }: { pct: number }) {
  const value = Math.max(0, Math.min(100, pct));
  const circumference = 2 * Math.PI * RING_RADIUS;
  const stroke = value >= 75 ? "#0b6f5e" : value >= 40 ? "#8a5a16" : "#e11d48";

  return (
    <div
      className="relative grid h-[120px] w-[120px] shrink-0 place-items-center"
      role="img"
      aria-label={`${formatPct(value)} of PO quantity shipped`}
    >
      <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90">
        <circle cx="56" cy="56" r={RING_RADIUS} fill="none" stroke="#e3f3ee" strokeWidth="7" />
        <circle
          cx="56"
          cy="56"
          r={RING_RADIUS}
          fill="none"
          stroke={stroke}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - value / 100)}
          className="ring-arc"
          style={{ "--circ": circumference } as CSSProperties}
        />
      </svg>
      <div className="absolute inset-[11px] grid place-items-center rounded-full bg-paper text-center">
        <div>
          <p className="num text-[20px] font-semibold leading-none text-ink">
            <CountUp value={value} format={formatPct} duration={1050} delay={120} />
          </p>
          <p className="mt-1 text-[8.5px] font-semibold uppercase tracking-[0.12em] text-slate-500">
            shipped
          </p>
        </div>
      </div>
    </div>
  );
}

function LedgerRow({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="flex items-baseline justify-between gap-2 border-b border-[#e7f2ee] pb-1.5 last:border-b-0 last:pb-0">
      <span className="text-[10.5px] text-slate-500">{label}</span>
      <span className={`font-mono text-[13px] font-semibold tabular-nums ${tone}`}>
        <CountUp value={value} format={formatQty} delay={180} />
      </span>
    </div>
  );
}

function OrderSnapshot({
  order,
  queries,
  onReset,
}: {
  order: OrderDetail;
  queries: QueryRow[];
  onReset: () => void;
}) {
  const pct = order.po_qty ? (order.delivered_qty / order.po_qty) * 100 : 0;
  const days = daysUntil(order.ex_factory);
  const openQueries = queries.filter((row) => row.status !== "Resolved" && row.status !== "Closed");

  const stages = (() => {
    const map = new Map<string, { ordered: number; delivered: number }>();
    for (const row of order.stages) {
      const current = map.get(row.source) ?? { ordered: 0, delivered: 0 };
      current.ordered += row.order_qty;
      current.delivered += row.delivered_qty;
      map.set(row.source, current);
    }
    return [...map.entries()]
      .map(([source, value]) => ({
        source,
        ordered: value.ordered,
        pct: value.ordered > 0 ? (value.delivered / value.ordered) * 100 : 0,
      }))
      .sort((a, b) => b.ordered - a.ordered)
      .slice(0, 4);
  })();

  const timing =
    days === null
      ? { tone: "neutral" as const, text: "no ex-factory date" }
      : days < 0
        ? { tone: "bad" as const, text: `${Math.abs(days)} days late` }
        : days === 0
          ? { tone: "warn" as const, text: "ex-factory today" }
          : days <= 7
            ? { tone: "warn" as const, text: `${days} days to ex-factory` }
            : { tone: "good" as const, text: `${days} days to ex-factory` };

  return (
    <div className="stagger-in" style={{ "--d": "40ms" } as CSSProperties}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-mono text-[10.5px] uppercase tracking-[0.1em] text-slate-500">
            {order.buyer || "your buyer"}
          </p>
          <h3 className="mt-1 text-[18px] font-semibold tracking-[-0.02em] text-ink">
            {order.order_no || "Your order"}
          </h3>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Ex-factory {formatDate(order.ex_factory)}
          </p>
        </div>
        <Pill tone={timing.tone}>{timing.text}</Pill>
      </div>

      <div className="mt-3 flex items-center gap-4 rounded-tile border border-line bg-[#f3fbf8] p-3">
        <OrderRing pct={pct} />
        <div className="min-w-0 flex-1">
          <LedgerRow label="PO quantity" value={order.po_qty} tone="text-ink" />
          <LedgerRow label="Shipped" value={order.delivered_qty} tone="text-emerald-700" />
          <LedgerRow label="Balance" value={order.balance_qty} tone="text-amber-700" />
        </div>
      </div>

      {stages.length > 0 ? (
        <div className="mt-3">
          <p className="kicker">Stage progress</p>
          <ul className="mt-2 space-y-2">
            {stages.map((stage, index) => (
              <li
                key={stage.source}
                className="stagger-in"
                style={{ "--d": `${120 + index * 70}ms` } as CSSProperties}
              >
                <div className="flex items-baseline justify-between gap-2 text-[10.5px]">
                  <span className="truncate text-slate-600">{stageLabel(stage.source)}</span>
                  <span className="shrink-0 font-mono tabular-nums text-slate-500">
                    {formatQty(stage.ordered)} · {formatPct(stage.pct)}
                  </span>
                </div>
                <div className="mt-1">
                  <Progress
                    value={stage.pct}
                    tone={stage.pct >= 75 ? "good" : stage.pct >= 40 ? "amber" : "bad"}
                    delay={140 + index * 70}
                  />
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
          Stage data will appear once your merchandise team records it. The PO totals above are
          already live.
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <Pill tone={openQueries.length > 0 ? "warn" : "good"}>
          {openQueries.length} open queries
        </Pill>
        <span className="text-[10.5px] text-slate-500">
          {queries.length} raised on this order.
        </span>
      </div>

      {openQueries.length > 0 ? (
        <ul className="mt-2 space-y-1">
          {openQueries.slice(0, 2).map((row) => (
            <li key={row.query_id} className="flex items-start justify-between gap-2 text-[10.5px]">
              <span className="min-w-0 truncate text-slate-600">{row.subject}</span>
              <span className="shrink-0 font-mono text-slate-500">{row.status}</span>
            </li>
          ))}
        </ul>
      ) : null}

      <div className="mt-4 flex flex-wrap gap-2">
        <Link to="/portal" className="btn-primary">
          Open full order view
        </Link>
        <button type="button" className="btn-ghost" onClick={onReset}>
          Check another PO
        </button>
      </div>
    </div>
  );
}

export default function ClientOrderCheck() {
  const [token, setToken] = useState<string | null>(() => loadPortalToken());
  const [selected, setSelected] = useState<string | null>(null);
  const [po, setPo] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");

  const access = usePortalAccess();
  const session = usePortalSession(token);
  const order = usePortalSessionOrder(token, selected);

  const orders: PortalOrderRow[] = session.data?.orders ?? [];

  // One order: open it straight away. Many: let the client pick.
  useEffect(() => {
    if (selected || !session.data) return;
    if (session.data.orders.length === 1) setSelected(session.data.orders[0].order_key);
  }, [session.data, selected]);

  function reset() {
    clearPortalToken();
    setToken(null);
    setSelected(null);
    setPo("");
    setEmail("");
    setError("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const result = await access.mutateAsync({ order_no: po.trim(), email: email.trim() });
      savePortalToken(result.token);
      setSelected(null);
      setToken(result.token);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not find that order.");
    }
  }

  if (!token) {
    return (
      <div>
        <p className="kicker">Client access</p>
        <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">Check your order</h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-slate-500">
          Enter your PO number and the email we hold for it. No password, no account.
        </p>

        <form className="mt-5 space-y-3" onSubmit={submit}>
          <label className="block">
            <span className="label">PO number</span>
            <input
              className="field"
              value={po}
              onChange={(event) => setPo(event.target.value)}
              placeholder="39-1234"
              autoComplete="off"
              required
            />
          </label>
          <label className="block">
            <span className="label">Email</span>
            <input
              className="field"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="buyer@company.com"
              autoComplete="email"
              required
            />
          </label>
          <button type="submit" className="btn-primary w-full py-2.5" disabled={access.isPending}>
            {access.isPending ? "Checking..." : "Show my order"}
          </button>
          {error ? (
            <p className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] leading-relaxed text-rose-700">
              <span aria-hidden className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-rose-500" />
              {error}
            </p>
          ) : null}
        </form>

        <p className="mt-4 border-t border-line pt-3 text-[10.5px] leading-relaxed text-slate-500">
          Use the PO and email from your order confirmation. If we cannot match them, ask your
          merchandiser for a link.
        </p>
      </div>
    );
  }

  if (session.isLoading) {
    return (
      <div className="space-y-2" aria-busy>
        <p className="kicker">Client access</p>
        <p className="text-[12px] text-slate-500">Loading your orders...</p>
        <div className="skeleton h-3 w-2/3" />
        <div className="skeleton h-24 w-full" />
        <div className="skeleton h-3 w-1/2" />
      </div>
    );
  }

  if (session.isError || !session.data) {
    return (
      <div>
        <p className="kicker">Client access</p>
        <h2 className="mt-1.5 text-[20px] font-semibold tracking-[-0.02em]">
          We could not open your orders
        </h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-slate-500">
          Your check may have expired.
          {session.error instanceof Error ? ` ${session.error.message}` : ""}
        </p>
        <button type="button" className="btn-secondary mt-4" onClick={reset}>
          Start again
        </button>
      </div>
    );
  }

  if (orders.length === 0) {
    return (
      <div>
        <p className="kicker">Client access</p>
        <h2 className="mt-1.5 text-[20px] font-semibold tracking-[-0.02em]">No orders yet</h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-slate-500">
          We have no open order for that email. Ask your merchandiser to register the PO.
        </p>
        <button type="button" className="btn-secondary mt-4" onClick={reset}>
          Check another PO
        </button>
      </div>
    );
  }

  return (
    <div>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="kicker">Client access</p>
          <h2 className="mt-1.5 text-[20px] font-semibold tracking-[-0.02em]">Your order</h2>
        </div>
        <button
          type="button"
          className="mt-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-500 transition-colors duration-200 hover:text-accent"
          onClick={reset}
        >
          Sign out
        </button>
      </div>

      {orders.length > 1 ? (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {orders.map((row) => {
            const active = row.order_key === selected;
            return (
              <button
                key={row.order_key}
                type="button"
                onClick={() => setSelected(row.order_key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10.5px] transition-colors duration-200 ${
                  active
                    ? "border-accent/50 bg-accent/10 text-accent"
                    : "border-line bg-white text-slate-600 hover:border-[#a7d8cf] hover:text-ink"
                }`}
              >
                {row.order_no || row.order_key}
                <span className="tabular-nums text-slate-400">{formatPct(row.completion_pct)}</span>
              </button>
            );
          })}
        </div>
      ) : null}

      <div className="mt-4">
        {selected === null ? (
          <p className="text-[12px] text-slate-500">Pick an order above to see its progress.</p>
        ) : order.isLoading ? (
          <div className="space-y-2" aria-busy>
            <div className="skeleton h-3 w-1/2" />
            <div className="skeleton h-24 w-full" />
          </div>
        ) : order.isError || !order.data ? (
          <p className="text-[12px] text-slate-500">
            Could not load this order.
            {order.error instanceof Error ? ` ${order.error.message}` : ""}
          </p>
        ) : (
          <OrderSnapshot order={order.data.order} queries={order.data.queries} onReset={reset} />
        )}
      </div>
    </div>
  );
}
