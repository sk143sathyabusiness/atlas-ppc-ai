import { useState } from "react";

import {
  usePortalAccess,
  usePortalSession,
  usePortalSessionOrder,
  usePortalSessionOrderQuery,
} from "../api/hooks";
import { Loading } from "../components/ui";
import { PortalOrderView } from "./Portal";

const SESSION_KEY = "atlas-portal-session";
const SESSION_MS = 7 * 24 * 60 * 60 * 1000;

function loadToken(): string | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw) as { token?: string; expires_at?: string };
    if (!data?.token || !data?.expires_at) return null;
    if (new Date(data.expires_at).getTime() < Date.now()) {
      localStorage.removeItem(SESSION_KEY);
      return null;
    }
    return data.token;
  } catch {
    return null;
  }
}

export default function PortalEntry() {
  const [token, setToken] = useState<string | null>(() => loadToken());
  const access = usePortalAccess();
  const session = usePortalSession(token);
  const [poNo, setPoNo] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);

  // Hooks must run unconditionally; the session order query is disabled
  // until an order is picked.
  const sessionOrder = usePortalSessionOrder(token, selected);
  const raise = usePortalSessionOrderQuery(token, selected);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const result = await access.mutateAsync({ order_no: poNo, email });
      localStorage.setItem(
        SESSION_KEY,
        JSON.stringify({
          token: result.token,
          expires_at: new Date(Date.now() + SESSION_MS).toISOString(),
        }),
      );
      setToken(result.token);
      setSelected(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start the portal session.");
    }
  }

  if (!token) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <div className="mx-auto max-w-md">
          <h1 className="text-[22px] font-semibold tracking-tight text-ink">Order status portal</h1>
          <p className="mt-1 text-xs text-slate-500">
            Enter your PO number and the email registered for it.
          </p>
          <form className="mt-4 space-y-3" onSubmit={onSubmit}>
            <label className="block">
              <span className="label">PO number</span>
              <input
                className="field"
                value={poNo}
                onChange={(event) => setPoNo(event.target.value)}
                placeholder="39-1234"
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
                required
              />
            </label>
            <button type="submit" className="btn-primary" disabled={access.isPending}>
              {access.isPending ? "Starting..." : "Start portal access"}
            </button>
            {error ? <p className="text-xs text-rose-600">{error}</p> : null}
          </form>
        </div>
      </div>
    );
  }

  if (session.isLoading) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <Loading label="Loading your orders..." />
      </div>
    );
  }

  if (session.isError || !session.data) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <p className="text-sm text-slate-500">
          Could not load your orders.
          {session.error
            ? ` ${session.error instanceof Error ? session.error.message : "request failed"}`
            : ""}
        </p>
      </div>
    );
  }

  const orders = session.data.orders;
  if (selected === null) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-6 sm:px-6">
        <h1 className="mb-4 text-[22px] font-semibold tracking-tight text-ink">Your orders</h1>
        {orders.length === 0 ? (
          <p className="text-sm text-slate-500">No orders found for your email.</p>
        ) : (
          <ul className="divide-y divide-line overflow-hidden rounded-tile border border-line bg-paper">
            {orders.map((row) => (
              <li key={row.order_key}>
                <button
                  type="button"
                  className="block w-full px-4 py-2.5 text-left text-sm font-medium text-ink hover:bg-paper"
                  onClick={() => setSelected(row.order_key)}
                >
                  {row.order_no || row.order_key}
                  {row.ex_factory ? ` · ex-factory ${row.ex_factory}` : ""}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  if (sessionOrder.isLoading) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <Loading label="Loading order..." />
      </div>
    );
  }
  if (sessionOrder.isError || !sessionOrder.data) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <p className="text-sm text-slate-500">
          Could not load this order.
          {sessionOrder.error
            ? ` ${sessionOrder.error instanceof Error ? sessionOrder.error.message : "request failed"}`
            : ""}
        </p>
      </div>
    );
  }
  const payload = sessionOrder.data;
  return (
    <PortalOrderView
      order={payload.order}
      queries={payload.queries}
      buyer={payload.buyer}
      raise={raise}
      onRefresh={() => void sessionOrder.refetch()}
    />
  );
}
