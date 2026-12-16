import { useState, type CSSProperties, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import ClientOrderCheck from "../components/ClientOrderCheck";

/**
 * Entry page for two different visitors.
 *
 * - Clients land on "Check your order": PO number plus the registered email,
 *   no account. The result renders on this page with live graphs.
 * - Staff open "Staff sign in" and use the company Supabase account.
 */

const STEP_LABELS = ["Data in", "Stages", "TNA", "Support", "Client"];

/** Decorative order-flow line on the dark panel. Draws once, no loops. */
function RouteLine() {
  return (
    <div aria-hidden className="relative mt-8 rounded-panel border border-white/[0.07] bg-white/[0.02] p-4">
      <svg viewBox="0 0 320 56" preserveAspectRatio="none" className="h-14 w-full">
        <path
          d="M2 44 C 46 44, 60 12, 108 12 S 168 44, 216 44 S 282 16, 318 16"
          fill="none"
          stroke="#a78bfa"
          strokeWidth="1.6"
          strokeLinecap="round"
          pathLength={1}
          vectorEffect="non-scaling-stroke"
          className="spark-path"
        />
        {[2, 108, 216, 318].map((x, index) => (
          <circle
            key={x}
            cx={x}
            cy={[44, 12, 44, 16][index]}
            r="2.4"
            fill="#67e8f9"
            vectorEffect="non-scaling-stroke"
            className="spark-area"
          />
        ))}
      </svg>
      <ol className="mt-2 flex items-center justify-between font-mono text-[9px] uppercase tracking-[0.14em] text-indigo-200/60">
        {STEP_LABELS.map((step, index) => (
          <li
            key={step}
            className="stagger-in"
            style={{ "--d": `${400 + index * 80}ms` } as CSSProperties}
          >
            {step}
          </li>
        ))}
      </ol>
    </div>
  );
}

function StaffSignIn() {
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await signIn(email.trim(), password);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <p className="kicker">Staff only</p>
      <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">Operations console</h2>
      <p className="mt-1.5 text-[12px] leading-relaxed text-slate-500">
        Use your company Supabase account.
      </p>

      <div className="mt-6 space-y-4">
        <div>
          <label className="label" htmlFor="email">
            Work email
          </label>
          <input
            id="email"
            type="email"
            autoComplete="email"
            placeholder="name@company.com"
            className="field"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            className="field"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </div>
        {error ? (
          <p className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] leading-relaxed text-rose-700">
            <span aria-hidden className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-rose-500" />
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn-primary w-full py-2.5" disabled={busy}>
          {busy ? "Signing in..." : "Sign in"}
        </button>
      </div>

      <p className="mt-5 border-t border-line pt-4 text-[11px] leading-relaxed text-slate-500">
        Accounts are created by the Supabase project admin. Ask for access if your email is not
        recognised.
      </p>
    </form>
  );
}

export default function Login() {
  const [mode, setMode] = useState<"client" | "staff">("client");

  const tab = (active: boolean) =>
    `flex-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold transition-all duration-200 ${
      active
        ? "bg-accent-grad text-white shadow-[0_6px_14px_-8px_rgba(109,74,255,0.9)]"
        : "text-indigo-950/55 hover:text-ink"
    }`;

  return (
    <div className="flex min-h-dvh flex-col bg-brand-grad text-white lg:flex-row">
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden border-r border-white/[0.08] p-10 lg:flex">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.22]"
          style={{
            backgroundImage:
              "linear-gradient(to right, rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.06) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
          }}
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -left-24 top-10 h-80 w-80 rounded-full bg-violet-500/30 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -right-20 bottom-0 h-96 w-96 rounded-full bg-sky-500/25 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute left-1/3 top-1/2 h-64 w-64 rounded-full bg-fuchsia-500/20 blur-3xl"
        />
        <div className="relative flex items-center gap-3">
          <img
            src="/atlas-logo.jpg"
            alt="ATLAS"
            className="h-11 w-auto rounded-lg ring-1 ring-inset ring-white/10"
            width={64}
            height={44}
          />
          <div>
            <p className="text-[13px] font-semibold leading-tight tracking-tight">ATLAS</p>
            <p className="mt-0.5 text-[9px] uppercase tracking-[0.2em] text-violet-300">PPC control</p>
          </div>
        </div>

        <div className="relative max-w-md">
          <p className="kicker text-violet-300">Client order tracking</p>
          <h1 className="mt-4 text-balance text-[38px] font-semibold leading-[1.02] tracking-[-0.03em]">
            See your order move, without an account.
          </h1>
          <p className="mt-4 max-w-sm text-[13px] leading-relaxed text-indigo-100/65">
            Your PO number and email open the live position: shipped against balance, stage
            progress and your open queries. Staff sign in below the same card.
          </p>
                    <ul className="mt-8 space-y-2.5 border-t border-white/[0.08] pt-6 text-[12px] text-indigo-100/70">
            {
              [
                "Shipped and balance against PO quantity",
                "Stage progress from yarn to pack",
                "Queries you raised, with current status",
              ].map((line, index) => (
                <li key={line} className="flex items-center gap-2.5">
                  <span
                    aria-hidden
                    className={`h-1.5 w-1.5 rounded-full ${
                      ["bg-violet-400", "bg-sky-400", "bg-fuchsia-400"][index]
                    }`}
                  />
                  {line}
                </li>
              ))
            }
          </ul>
          <RouteLine />
        </div>

        <p className="relative font-mono text-[10px] uppercase tracking-[0.14em] text-slate-600">
          ATLAS PPC AI / v1.0
        </p>
      </div>

      <div className="relative flex flex-1 items-start justify-center overflow-hidden bg-shell px-5 py-10 lg:items-center">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-24 top-0 h-72 w-72 rounded-full bg-sky-300/30 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -left-20 bottom-0 h-72 w-72 rounded-full bg-fuchsia-300/25 blur-3xl"
        />
        <div className="w-full max-w-[460px]">
          <div className="mb-4 flex items-center gap-2.5 lg:hidden">
            <img src="/atlas-logo.jpg" alt="ATLAS" className="h-9 w-auto rounded" width={53} height={36} />
            <div>
              <p className="text-[13px] font-semibold leading-tight text-white">ATLAS</p>
              <p className="text-[9px] uppercase tracking-[0.18em] text-accent">PPC control</p>
            </div>
          </div>

          <div
            role="tablist"
            aria-label="Choose how to enter"
            className="mb-3 flex items-center gap-1 rounded-panel border border-line bg-paper p-1 shadow-card"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "client"}
              className={tab(mode === "client")}
              onClick={() => setMode("client")}
            >
              Client · my order
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "staff"}
              className={tab(mode === "staff")}
              onClick={() => setMode("staff")}
            >
              Staff sign in
            </button>
          </div>

          <div className="glass relative rounded-panel border border-line p-6 text-ink shadow-lift">
            <span
              aria-hidden
              className="absolute inset-x-6 top-0 h-[3px] rounded-b-full bg-accent-grad"
            />
            {mode === "client" ? <ClientOrderCheck /> : <StaffSignIn />}
          </div>

          <p className="mt-3 text-center text-[10.5px] text-slate-500">
            Need the full order history?{" "}
            <Link to="/portal" className="font-semibold text-accent underline-offset-2 hover:underline">
              Open the order portal
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
