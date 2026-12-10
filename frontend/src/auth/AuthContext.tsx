import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Session, User } from "@supabase/supabase-js";

import { clearAccessTokenCache } from "../api/client";
import { authEnabled, getSupabase } from "../lib/supabase";

interface AuthValue {
  enabled: boolean;
  loading: boolean;
  session: Session | null;
  user: User | null;
  actor: string;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function actorName(user: User | null): string {
  if (!user) return "local";
  const meta = user.user_metadata as { full_name?: string; name?: string } | undefined;
  return user.email ?? meta?.full_name ?? meta?.name ?? user.id;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(authEnabled);
  const clientRef = useRef<Awaited<ReturnType<typeof getSupabase>>>(null);

  useEffect(() => {
    if (!authEnabled) return;
    let mounted = true;
    let unsubscribe: (() => void) | undefined;
    void getSupabase()
      .then(async (supabase) => {
        if (!supabase) {
          // The auth chunk failed to load: surface the login gate instead of
          // hanging on "checking session" forever.
          if (mounted) setLoading(false);
          return;
        }
        if (!mounted) return;
        clientRef.current = supabase;
        const { data } = supabase.auth.onAuthStateChange((_event, next) => {
          if (!mounted) return;
          // Never serve the previous account's bearer token to a new session.
          clearAccessTokenCache();
          setSession(next);
          setLoading(false);
        });
        unsubscribe = () => data.subscription.unsubscribe();
        const { data: existing } = await supabase.auth.getSession();
        if (mounted) {
          setSession(existing.session);
          setLoading(false);
        }
      })
      .catch(() => {
        // A failed session read must not leave the app stuck on the boot screen.
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
      unsubscribe?.();
    };
  }, []);

  const value = useMemo<AuthValue>(
    () => ({
      enabled: authEnabled,
      loading,
      session,
      user: session?.user ?? null,
      actor: actorName(session?.user ?? null),
      async signIn(email, password) {
        const supabase = clientRef.current ?? (await getSupabase());
        clientRef.current = supabase;
        if (!supabase) return;
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw new Error(error.message);
      },
      async signOut() {
        const supabase = clientRef.current ?? (await getSupabase());
        clearAccessTokenCache();
        await supabase?.auth.signOut();
      },
    }),
    [loading, session],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider.");
  return value;
}
