import type { SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL ?? "";
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY ?? "";

/** Login is active only when both browser-safe Supabase values are present. */
export const authEnabled = Boolean(
  url && anonKey && import.meta.env.VITE_DISABLE_AUTH !== "true",
);

let clientPromise: Promise<SupabaseClient | null> | null = null;
let client: SupabaseClient | null = null;

/**
 * Loads the auth library on first use instead of at module evaluation, so
 * it stays out of the eagerly preloaded bundle on pages that never sign in
 * (e.g. the public portal) and downloads in parallel with first paint
 * rather than blocking it.
 */
export async function getSupabase(): Promise<SupabaseClient | null> {
  if (!authEnabled) return null;
  if (client) return client;
  if (!clientPromise) {
    clientPromise = import("@supabase/supabase-js")
      .then(({ createClient }) => {
        client = createClient(url, anonKey, {
          auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: false },
        });
        return client;
      })
      .catch(() => {
        // A failed chunk load (flaky network) must not poison every later
        // call: drop the rejected promise so the next attempt re-imports.
        clientPromise = null;
        return null;
      });
  }
  return clientPromise;
}

/** Synchronous peek for callers that already hold a client (none at boot). */
export function peekSupabase(): SupabaseClient | null {
  return client;
}
