# Handover

Updated: 2026-12-10

## Changed files
- Backend: `redis_cache.py`, `services/fact_cache.py`, `services/response_cache.py`,
  `services/workflow.py`, `routers/cache_admin.py`, `routers/workflow.py`,
  `scripts/warm_redis.py`; modified `app.py`, `worker.py`, `settings.py`,
  `supabase.py`, `services/analytics.py`, `services/modules.py`,
  `services/ingest.py`, `routers/uploads.py`, `schemas.py`, `wrangler.toml`.
- Frontend: `auth/RoleContext.tsx`, `pages/Workflow.tsx`; modified `App.tsx`,
  `components/Layout.tsx`, `pages/Uploads.tsx`, `api/client.ts`, `api/hooks.ts`,
  `lib/types.ts`, `index.css`, `package.json`, `package-lock.json`.

## Verification
- `compileall`, `npm run build` PASS. Prod API 200 for workflow, dashboard,
  modules, analytics; frontend root 200.
- `xlsx` is lazily imported; initial bundle 936 kB, xlsx chunk 429 kB.
- `npm install xlsx` reported 5 audit findings (2 moderate, 3 high) — review.

## Pending
1. Commit + push (user requested push).
2. Live browser walkthrough after login (workflow expand/collapse, role switch,
   upload a small workbook); not run — no credentials.
3. Ingest a real master workbook to populate `fact_master`.
4. Re-run `scripts/warm_redis.py` after data changes.
5. Untracked `atlas logo.jpeg` left intentionally uncommitted.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
