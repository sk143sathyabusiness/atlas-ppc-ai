# Handover

Updated: 2026-12-10

## Render form values (plain Web Service)
- Name: `atlas-ppc-ai` · Branch: `main` · Region: Singapore · Compute: Free
- Recommended Language: **Python**. Build `pip install -r requirements-docker.txt`,
  Start `uvicorn src.app:app --host 0.0.0.0 --port $PORT`.
- If Language is **Docker**: Root Directory `backend`, Dockerfile Path
  `./Dockerfile`, Docker Command blank. `backend/Dockerfile` now uses
  `CMD ["sh","-c","uvicorn src.app:app --host 0.0.0.0 --port ${PORT:-8080}"]`
  so Render's PORT is honoured.
- Health Check Path: `/api/health` (never `/healthz`).
- Secret Files: not needed; set env vars in the dashboard instead.
- Env vars: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `API_KEY`,
  `REDIS_HOST`, `REDIS_PORT`, `REDIS_USER`, `REDIS_PASSWORD`,
  `CORS_ORIGINS=https://atlasppcworkflow.dpdns.org,https://www.atlasppcworkflow.dpdns.org`
  (plus optional mail/assistant vars).
- Auto-Deploy: On Commit. Pre-Deploy: blank.

## Frontend architecture (2026-12-10)
- Design tokens live in `frontend/tailwind.config.js` + `frontend/src/index.css`;
  keep `text-ink`, `bg-brand`, `border-line`, `bg-shell` names when editing pages.
- All workspace routes are `React.lazy` in `frontend/src/App.tsx`; add new routes
  there **and** to the loader map in `frontend/src/lib/prefetch.ts`.
- `PageSkeleton` is the Suspense fallback; `Overview` also renders it while querying.
- Shared primitives (`Panel`, `KpiCard`, `Pill`, `Progress`, `EmptyState`) are in
  `frontend/src/components/ui.tsx`; page signatures were preserved.
- No animation library installed; motion is CSS-only (`reveal`, `animate-pulse-dot`,
  `skeleton` shimmer) to avoid new dependencies.

## Frontend build (2026-12-10)
- `frontend/index.html` is source: it must point at `/src/main.tsx`. Never let a
  build write generated asset tags back into it — that is how the bundle
  regressed to `19 modules` with chained chunk names.
- `npm run build` = `tsc -b && vite build --mode production`; output stays in
  `frontend/dist` (git-ignored) and `wrangler.jsonc` serves it. Do not commit
  `dist/` or copy it to `frontend/` root again; `public/` already holds the logo,
  favicon and fonts.
- `frontend/vite.config.ts` splits vendor chunks by package name; the Overview
  chart is the lazy `pages/OverviewTrendChart.tsx`, so recharts must be imported
  only from lazy modules, never from `Overview.tsx` directly.

## Upload progress (2026-12-10)
- Any new multipart upload should call `uploadForm(path, form, onProgress?)` from
  `frontend/src/api/client.ts` — `fetch` cannot report upload bytes.
- `ProgressMeter` (`frontend/src/lib/progress.ts`) turns a byte/row counter into
  percent + ETA; reuse it rather than hand-rolling timers.
- Server mode uploads the file twice by design: once for the preview request and
  once for ingest (`/api/uploads/preview`, then `/api/uploads/excel`).

## Workers httpx quirk (2026-12-10)
- Cloudflare's Python runtime serves httpx through
  `httpx._transports.jsfetch`, which reads every reply with
  `response.body.getReader()`. Fetch leaves `body` null on 204/205/304, so any
  PostgREST call sent with `Prefer: return=minimal` (our `supabase.delete`, and
  `update(returning=False)`) failed with
  `'JsNull' object has no attribute 'getReader'` (HTTP 500 in the UI).
- `backend/worker.py::_patch_httpx_null_bodies()` wraps
  `_js_response_to_python` at startup so those replies come back as an empty
  `httpx.Response`. Keep the patch in `worker.py` — `python_modules/` is
  regenerated per deploy and git-ignored, so editing it there would be lost.
- Symptom to recognise: `upload_batches` rows stuck at `status=processing`.

## Cloud drives (2026-12-10)
- Google Drive / Dropbox / OneDrive only (Mega has no listing/download API here).
  Each needs an OAuth app; set `CLOUD_CALLBACK_URL`, `<PROVIDER>_CLIENT_ID`,
  `<PROVIDER>_CLIENT_SECRET`, and `CLOUD_STATE_SECRET` (falls back to `API_KEY`).
  Redirect URI to register: `<CLOUD_CALLBACK_URL>/api/cloud/auth/<provider>/callback`.
- Run the `cloud_tokens` / `cloud_sync` DDL at the end of `backend/sql/schema.sql`
  in the Supabase SQL editor before deploying; the tables do not exist yet.
- `/api/cloud/sync` re-ingests only files whose provider `modifiedTime` moved past
  the stored `cloud_sync.last_modified`; `POST /api/cloud/ingest/{provider}/{id}`
  takes an optional `name` so ingest can skip the extra listing call.
- Frontend entry point: the "Import from cloud" button on `/uploads` opens
  `components/CloudFilePicker.tsx`; API calls live in `api/client.ts`, not in
  `lib/cloud.ts` (that file is types + labels only).

## Support workspace (2026-12-10)
- `/support` = department tickets tab, `/support/queries` = buyer queries tab;
  both render `frontend/src/pages/Tickets.tsx` (`Support` shell + `TicketDesk`
  + `QueryDesk`). `/tickets` and `/queries` are `Navigate` redirects.
- The old standalone `pages/Queries.tsx` was deleted; add query features inside
  `QueryDesk` from now on. Both desks use separate backends (`/api/tickets`,
  `/api/queries`) — merging the page did not change the data model.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
