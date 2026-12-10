import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL ?? "";
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY ?? "";

/** Login is active only when both browser-safe Supabase values are present. */
export const authEnabled = Boolean(
  url && anonKey && import.meta.env.VITE_DISABLE_AUTH !== "true",
);

export const supabase: SupabaseClient | null = authEnabled
  ? createClient(url, anonKey, {
      auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: false },
    })
  : null;
