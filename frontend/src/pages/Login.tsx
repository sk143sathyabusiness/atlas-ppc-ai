import { useState, type FormEvent } from "react";

import { useAuth } from "../auth/AuthContext";

export default function Login() {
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
    <div className="flex min-h-dvh flex-col bg-brand text-white lg:flex-row">
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden border-r border-white/[0.07] p-10 lg:flex">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.22]"
          style={{
            backgroundImage:
              "linear-gradient(to right, rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.06) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
          }}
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
            <p className="mt-0.5 text-[9px] uppercase tracking-[0.2em] text-accent">PPC control</p>
          </div>
        </div>

        <div className="relative max-w-md">
          <p className="kicker text-slate-500">Production control workspace</p>
          <h1 className="mt-4 text-[38px] font-semibold leading-[1.02] tracking-[-0.03em]">
            The whole order book, before the morning meeting.
          </h1>
          <p className="mt-4 max-w-sm text-[13px] leading-relaxed text-slate-400">
            Order status, stage progress, TNA and buyer queries in one console. Your name is
            attached to every task and ingest you record.
          </p>
          <ul className="mt-8 space-y-2.5 border-t border-white/[0.07] pt-6 text-[12px] text-slate-400">
            {[
              "Ex-factory slippage surfaced first",
              "Stage ledgers reconciled against PO qty",
              "TNA owners and deadlines on one thread",
            ].map((line) => (
              <li key={line} className="flex items-center gap-2.5">
                <span aria-hidden className="h-1 w-1 rounded-full bg-accent" />
                {line}
              </li>
            ))}
          </ul>
        </div>

        <p className="relative font-mono text-[10px] uppercase tracking-[0.14em] text-slate-600">
          ATLAS PPC AI / v1.0
        </p>
      </div>

      <div className="flex flex-1 items-center justify-center bg-shell px-5 py-12">
        <form
          className="w-full max-w-[380px] rounded-panel border border-line bg-paper p-7 text-ink shadow-lift"
          onSubmit={submit}
        >
          <div className="mb-6 flex items-center gap-2.5 lg:hidden">
            <img src="/atlas-logo.jpg" alt="ATLAS" className="h-9 w-auto rounded" width={53} height={36} />
            <div>
              <p className="text-[13px] font-semibold leading-tight text-ink">ATLAS</p>
              <p className="text-[9px] uppercase tracking-[0.18em] text-accent">PPC control</p>
            </div>
          </div>

          <p className="kicker">Sign in</p>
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
            Accounts are created by the Supabase project admin. Ask for access if your email is
            not recognised.
          </p>
        </form>
      </div>
    </div>
  );
}
