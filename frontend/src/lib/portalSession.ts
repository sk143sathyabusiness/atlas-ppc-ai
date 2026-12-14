const SESSION_KEY = "atlas-portal-session";
const SESSION_MS = 7 * 24 * 60 * 60 * 1000;

/**
 * The client session token is kept in localStorage under one key so the login
 * page check, `/portal` and any later visit share the same 7-day window.
 */
export function loadPortalToken(): string | null {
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

export function savePortalToken(token: string): void {
  try {
    localStorage.setItem(
      SESSION_KEY,
      JSON.stringify({
        token,
        expires_at: new Date(Date.now() + SESSION_MS).toISOString(),
      }),
    );
  } catch {
    // Private mode or storage full: the in-memory token still works.
  }
}

export function clearPortalToken(): void {
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    // Nothing to clear.
  }
}
