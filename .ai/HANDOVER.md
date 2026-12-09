# Handover

Updated: 2026-12-09

## Changed files (this release)
- Backend: `sql/schema.sql` (+5 tables, RLS enabled, **no anon
  policies** — deliberate); new `services/{contacts,queries,mailer}.py`,
  `routers/{contacts,queries}.py`; `settings.py` (PORTAL_BASE_URL,
  SHARE_LINK_DAYS, SMTP_*, MAIL_API_URL/KEY, QUERY_OFFICIALS), `schemas.py`
  (+6 models), `app.py` (router registration).
- Frontend: new `pages/{Contacts,Queries,Portal}.tsx`, `App.tsx` (portal
  route outside auth gate, nav 12/13), `Layout.tsx`, `api/{client,hooks}.ts`,
  `lib/types.ts`; Phase-1 redesign in `index.css`, `tailwind.config.js`,
  `index.html`, `components/{ui,Layout}.tsx`, `pages/{Login,Overview}.tsx`;
  assets `public/atlas-logo.jpg`, `public/fonts/*`.
- Notes: `.ai/STATE.md`, `.ai/HANDOVER.md` refreshed.

## Verification (evidence)
- `npm run build` (tsc -b && vite build): PASS — 740 modules.
- `C:\Python314\python.exe -m compileall -q src`: PASS.
- API smoke vs local uvicorn :8000 — `/api/contacts`,
  `/api/contacts/share-links`, `/api/queries`,
  `/api/queries/{id}/events` → 401 without token; portal bad token →
  503 (table missing locally) / 404 logic in code; `?status=Bogus` →
  rejected; `mailer._safe_header` strips CR/LF.
- agent-browser: login page (logo + form), `/portal/not-a-real-token`
  error state. Post-auth pages NOT browser-tested (no credentials).

## Blockers / pending
1. **User must run the new `backend/sql/schema.sql` block in Supabase SQL
   editor** — tables `buyer_contacts`, `share_links`, `queries`,
   `query_events`, `notifications` + indexes + RLS (no anon read).
2. Live end-to-end flows (create contact → share link → portal view →
   raise query → transition) pending after schema + login.
3. Deploys: `wrangler deploy` in `frontend/` and `backend/` after push.
4. Untracked stray `atlas logo.jpeg` at repo root — not referenced by the
   app, left uncommitted intentionally.

## Next action
1. Commit (sentence-case message) + push to `origin/main`.
2. `wrangler deploy` frontend then backend; confirm prod health.
3. Hand user the Supabase SQL block; verify live flows; log in
   `.ai/TESTING.md`.

## Reminders
- Do not read `.env`; no package installs; no secret material in `.ai/`;
  run `projectmemory checkpoint` after this milestone.
