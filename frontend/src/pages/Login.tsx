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

const PROBLEM =
  "Order data sits in many spreadsheets and email threads. Nobody can quickly say where an order is, how much has shipped, or which orders will miss the ex-factory date. ATLAS brings the order book, production stages, deadlines and queries into one live view.";

const STEPS: { name: string; text: string }[] = [
  { name: "Data in", text: "Load the master order workbook and stage sheets." },
  { name: "Orders", text: "Compare PO quantity, shipped and balance for every order." },
  { name: "Stages", text: "Follow yarn, fabric, cutting, stitching and packing." },
  { name: "TNA", text: "Plan tasks against deadlines and catch late work early." },
  { name: "Support", text: "Raise department tickets and buyer queries." },
  { name: "Client", text: "Buyers check their order with a PO number and email." },
];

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
        ? "bg-accent-grad text-white shadow-[0_6px_14px_-8px_rgba(15,138,116,0.9)]"
        : "text-ink/55 hover:text-ink"
    }`;

  return (
    <div className="flex min-h-dvh flex-col bg-brand-grad text-ink lg:flex-row">
      <div className="relative hidden w-[46%] flex-col overflow-hidden border-r border-line lg:flex">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.22]"
          style={{
            backgroundImage:
              "linear-gradient(to right, rgba(15,138,116,0.08) 1px, transparent 1px), linear-gradient(to bottom, rgba(15,138,116,0.08) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
          }}
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -left-24 top-10 h-80 w-80 rounded-full bg-sea-300/40 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -right-20 bottom-0 h-96 w-96 rounded-full bg-sky-300/35 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute left-1/3 top-1/2 h-64 w-64 rounded-full bg-amber-300/30 blur-3xl"
        />
        <div className="relative flex h-full flex-col justify-between gap-8 overflow-y-auto p-10">
          <div className="flex items-center gap-3">
            <img
              src="/atlas-logo.jpg"
              alt="ATLAS"
              className="h-11 w-auto rounded-lg ring-1 ring-inset ring-line"
              width={64}
              height={44}
            />
            <div>
              <p className="text-[13px] font-semibold leading-tight tracking-tight">ATLAS</p>
              <p className="mt-0.5 text-[9px] uppercase tracking-[0.2em] text-accent">
                PPC control
              </p>
            </div>
          </div>

          <div className="relative max-w-md">
            <p className="kicker text-accent">What ATLAS does</p>
            <h1 className="mt-3 text-balance text-[30px] font-semibold leading-[1.06] tracking-[-0.03em]">
              One place to run every order, from data in to shipment.
            </h1>

            <div className="mt-5 rounded-tile border border-line bg-white/70 p-4">
              <p className="kicker">The problem it solves</p>
              <p className="mt-2 text-[12px] leading-relaxed text-slate-600">{PROBLEM}</p>
            </div>

            <div className="mt-5">
              <p className="kicker">Steps in the process</p>
              <ol className="mt-3 space-y-2.5 border-t border-line pt-4">
                {STEPS.map((step, index) => (
                  <li
                    key={step.name}
                    className="stagger-in flex items-start gap-2.5"
                    style={{ "--d": `${300 + index * 70}ms` } as CSSProperties}
                  >
                    <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-accent/10 font-mono text-[10px] font-semibold text-accent">
                      {index + 1}
                    </span>
                    <p className="text-[12px] leading-snug text-slate-600">
                      <span className="font-semibold text-ink">{step.name}.</span> {step.text}
                    </p>
                  </li>
                ))}
              </ol>
            </div>

            <p className="mt-5 border-t border-line pt-4 text-[11.5px] leading-relaxed text-slate-500">
              Buyers can check their own order here with a PO number and email. No account is
              needed.
            </p>
          </div>

          <p className="relative font-mono text-[10px] uppercase tracking-[0.14em] text-slate-500">
            ATLAS PPC AI / v1.0
          </p>
        </div>
      </div>

      <div className="relative flex flex-1 items-start justify-center overflow-hidden bg-shell px-5 py-10 lg:items-center">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-24 top-0 h-72 w-72 rounded-full bg-sky-200/40 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -left-20 bottom-0 h-72 w-72 rounded-full bg-amber-200/40 blur-3xl"
        />
        <div className="w-full max-w-[460px]">
          <div className="mb-4 flex items-center gap-2.5 lg:hidden">
            <img src="/atlas-logo.jpg" alt="ATLAS" className="h-9 w-auto rounded" width={53} height={36} />
            <div>
              <p className="text-[13px] font-semibold leading-tight text-ink">ATLAS</p>
              <p className="text-[9px] uppercase tracking-[0.18em] text-accent">PPC control</p>
            </div>
          </div>

          <div className="mb-3 rounded-panel border border-line bg-paper p-4 shadow-card lg:hidden">
            <p className="text-[13px] font-semibold leading-snug text-ink">
              One place to run every order, from data in to shipment.
            </p>
            <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{PROBLEM}</p>
            <ol className="mt-3 flex flex-wrap gap-1.5">
              {STEPS.map((step, index) => (
                <li
                  key={step.name}
                  className="rounded-full border border-line bg-white px-2 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.08em] text-slate-600"
                >
                  {index + 1}. {step.name}
                </li>
              ))}
            </ol>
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
