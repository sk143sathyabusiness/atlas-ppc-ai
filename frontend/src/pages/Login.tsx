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
    <div className="flex min-h-screen bg-brand text-white">
      <div className="hidden w-[45%] flex-col justify-between border-r border-white/10 p-10 lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center bg-amber-500 text-base font-bold text-brand">
            A
          </span>
          <div>
            <p className="text-sm font-semibold leading-tight">ATLAS</p>
            <p className="text-[10px] uppercase tracking-[0.18em] text-amber-400">PPC control</p>
          </div>
        </div>
        <div>
          <p className="kicker text-slate-400">Production control workspace</p>
          <h1 className="mt-3 max-w-md text-3xl font-semibold leading-tight">
            Order status, stage progress and TNA in one screen.
          </h1>
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate-400">
            Sign in with the company Supabase account. Your name is attached to every task
            and upload you record.
          </p>
        </div>
        <p className="font-mono text-[11px] text-slate-500">ATLAS PPC AI / v1.0</p>
      </div>

      <div className="flex flex-1 items-center justify-center px-5 py-12">
        <form className="w-full max-w-sm border border-white/10 bg-steel p-7" onSubmit={submit}>
          <p className="kicker text-amber-400">Sign in</p>
          <h2 className="mt-1 text-xl font-semibold">Operations console</h2>
          <div className="mt-6 space-y-4">
            <div>
              <label className="label text-slate-400" htmlFor="email">
                Work email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                className="w-full border border-white/15 bg-brand px-3 py-2 text-sm text-white outline-none placeholder:text-slate-600 focus:border-amber-500"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </div>
            <div>
              <label className="label text-slate-400" htmlFor="password">
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                className="w-full border border-white/15 bg-brand px-3 py-2 text-sm text-white outline-none focus:border-amber-500"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </div>
            {error ? (
              <p className="border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                {error}
              </p>
            ) : null}
            <button type="submit" className="btn-signal w-full" disabled={busy}>
              {busy ? "Signing in..." : "Sign in"}
            </button>
          </div>
          <p className="mt-5 border-t border-white/10 pt-4 text-[11px] leading-relaxed text-slate-500">
            Accounts are created by the Supabase project admin. Ask for access if your email
            is not recognised.
          </p>
        </form>
      </div>
    </div>
  );
}
