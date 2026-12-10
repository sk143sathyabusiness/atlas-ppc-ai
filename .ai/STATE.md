# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Department Support Ticket System with optional deadline, higher-official tagging, and automatic `supportatlasppc@gmail.com` Gmail SMTP support. **Backend complete.**

## Current focus
- Cloud drives (Google Drive / Dropbox / OneDrive) implemented end to end but not deployed: the OAuth app credentials and the `cloud_tokens` / `cloud_sync` DDL are still missing in production.
- Upload 500 fix (`'JsNull' object has no attribute 'getReader'`) is deployed. Next: re-run a signed-in upload and clear the two `processing` rows.
- Frontend bundle was one 488 kB entry; it is now split (entry 44 kB) and deployed (2026-12-10).

## Completed
- `frontend/tailwind.config.js`, `frontend/src/index.css`: new token set (warm paper `shell`, off-black `brand`, single sienna `accent`, `line`, `panel` radius 14px, tinted shadows, shimmer/fade-up/pulse-dot keyframes); restyled `.card`, `.table-base`, `.field`, `.btn-*`, plus `.chip`, `.ledger`, `.skeleton`.
- `frontend/src/components/ui.tsx`: rebuilt `PageHeader`, `KpiCard`, `Panel` (+ optional `eyebrow`), `Progress`, `Pill`, `Loading`, `ErrorNote`, `EmptyState`; added `Skeleton` and `PageSkeleton`. Export names kept so existing pages compile unchanged.
- `frontend/src/components/Layout.tsx`: new shell (248px dark rail, grouped nav with active rail + code numerals, `/` search, sticky translucent header showing current view, mobile chip nav, role switch).
- `frontend/src/App.tsx`: route-level `React.lazy` + single `Suspense` with `PageSkeleton`; only shell, login gate and portal stay eager.
- `frontend/src/lib/prefetch.ts`: hover/focus chunk prefetch, once per path.
- `frontend/src/main.tsx`: query defaults `staleTime 60s`, `gcTime 10min`, retry 1.
- `frontend/src/pages/Overview.tsx`: rebuilt value-first layout (split hero with completion ring + shipped/balance ledger, 4 KPI cards, watchlist table, "Act next" ranked action list derived from real fields, delivery-load chart, top buyers, stage completion, cut-to-pack).
- `frontend/src/pages/Login.tsx`: matching split-screen login (grid texture, hairline list, paper card form).
- Support merge: `frontend/src/pages/Tickets.tsx` is now the Support page — tabbed "Department tickets" (full ticket desk: create with dept route, dept email autofill, order/buyer, optional deadline, priority, configured + custom official tagging, mail results, 6 KPIs, status/dept/deadline filters, search, detail with tagging, transitions and history) and "Buyer queries" (raise query, severity, status workflow, transitions, history). `frontend/src/pages/Queries.tsx` deleted.
- Routes: `/support` (tickets), `/support/queries` (queries); `/tickets` and `/queries` redirect with `Navigate`. Sidebar shows a single "Support" item (code 16); prefetch map updated.
- Upload progress + ETA: `frontend/src/lib/progress.ts` (new) holds `ProgressMeter` (EWMA throughput → percent/ETA) and `formatEta`/`formatBytes`/`formatElapsed`. `frontend/src/api/client.ts` gained `uploadForm()` (XHR, since fetch cannot report upload progress) and `uploadPreview`/`uploadExcel` take an optional `onProgress` callback. `frontend/src/pages/Uploads.tsx` now shows a status block with label, percent, transferred bytes, transfer rate, rows remaining and "Ns left"; server mode reports the real upload and then a 100% "Parsing workbook on the server" state, browser mode reports an indeterminate bar while `readSheets` parses and row-based percent/ETA during batching.
- Upload 500 fix: the deployed API is a Cloudflare Python Worker; httpx's Pyodide transport calls `response.body.getReader()`, and PostgREST answers `Prefer: return=minimal` DELETE/PATCH with 204 No Content, whose fetch body is null. `backend/worker.py` now patches `httpx._transports.jsfetch._js_response_to_python` (`_patch_httpx_null_bodies`) so null-body replies become an empty `httpx.Response`. Explains the frozen `processing` rows: `begin_upload` creates the batch row, then `supabase.delete()` raised.
- Frontend bundle split: `frontend/vite.config.ts` groups vendor chunks by package (`vendor-react`, `vendor-charts`, `vendor-excel`, `vendor-supabase`, `vendor-query`, `vendor-misc`) and the Overview delivery chart moved to the new lazily loaded `frontend/src/pages/OverviewTrendChart.tsx` (`lazy(() => import(...))` + `Suspense`), so recharts loads only when the chart renders. The earlier `lazy(() => import("recharts"))` used as `<Recharts>{render}</Recharts>` was invalid React (module namespace is not a component) and was replaced.
- Build pipeline repair: `npm run build` used to copy `dist/*` over `frontend/` root, which overwrote the *source* `index.html` with built asset tags. Every later build then bundled the previous bundle (19 modules, chained chunk names, no vendor split). `frontend/index.html` is back to `<script type="module" src="/src/main.tsx">`, the copy step is gone from `frontend/package.json`, `frontend/dist/` and `frontend/assets/` are git-ignored, and 99 tracked build outputs (`frontend/assets/*`, `frontend/dist/*`, `frontend/fonts/*`, root `atlas-logo.jpg`, `favicon.svg` — all duplicated from `public/`) were removed. `wrangler.jsonc` already serves `./dist`.
- Cloud drives: `backend/src/services/cloud_sync.py` downloads workbooks from Google Drive, Dropbox and OneDrive and runs them through `ingest_workbook`, remembering per-file `last_modified` in `cloud_sync` so `/api/cloud/sync` only re-ingests changed files. `backend/src/routers/cloud_upload.py` exposes `/api/cloud/providers`, `/tokens`, `/auth/{provider}`, `/auth/{provider}/callback`, `/files/{provider}`, `/ingest/{provider}/{file_id}`, `/sync` and `DELETE /tokens/{provider}`; the OAuth `state` is an HMAC of the user id (`CLOUD_STATE_SECRET`, falls back to `API_KEY`), so the callback needs no bearer token. `backend/src/auth.py` gained `require_user_id` (there was no `get_current_user`, which made the whole app fail to import). `backend/sql/schema.sql` holds `cloud_tokens` and `cloud_sync` with text `user_id` (matches `support_tickets.created_by` style and the dev "local" actor); a duplicate, conflicting `backend/migrations/cloud_storage.sql` was removed.
- Cloud drives frontend: `frontend/src/lib/cloud.ts` is types + labels only; `frontend/src/api/client.ts` has `cloudProviders`/`cloudTokens`/`cloudAuthUrl`/`cloudFiles`/`ingestCloudFile`/`cloudSync`/`disconnectCloud` going through the authenticated `request()`; `frontend/src/components/CloudFilePicker.tsx` lists drives, offers Connect (opens the consent URL) and Browse, and `frontend/src/pages/Uploads.tsx` renders it behind the existing "Import from cloud" button.
- Earlier ticket work: `backend/src/settings.py`, `backend/src/services/mailer.py`, `backend/sql/schema.sql`, `backend/src/schemas.py`, `backend/src/services/tickets.py`, `backend/src/routers/tickets.py`, `backend/src/app.py`, `frontend/src/pages/Tickets.tsx`, `frontend/src/api/*`, `frontend/src/lib/types.ts`.

## Verification
- `npx tsc -b --force && npm run build` in `frontend/`: PASS after the upload progress change (Uploads chunk 4.90 kB gzip, shell 139.36 kB gzip, CSS 8.58 kB gzip).
- No visual/browser check run (headless Chrome unavailable); the progress block and its ETA have not been seen rendering.
- Backend `compileall`: PASS (earlier session).
- `python -m py_compile worker.py` and `import src.app`: PASS after the null-body guard.
- Null-body guard simulated locally with a stubbed `httpx._transports.jsfetch` (204 → empty `httpx.Response`, real streams still delegated, patch idempotent): PASS.
- `cd backend && npx wrangler deploy`: PASS — `atlas-ppc-ai-api` version `14c1407d-fbaa-4f2f-bf8e-4740ad812da2`; `/api/health` afterwards 200 with `database: connected`. A real signed-in workbook upload has not been re-run.
- Stale batches cleared: four `upload_batches` rows left at `status=processing` by the 500 (2026-12-10 02:04 and 09:53/09:54) were marked `failed` with "Upload interrupted by a server error before any rows were written; superseded." via `finish_upload(..., failed=True)`; `/api/uploads` now reports 9 rows, 0 processing.
- `cd frontend && npm run build` (clean `dist`): PASS — 748 modules, entry `index-*.js` 43.99 kB (gzip 13.27), `vendor-react` 164.95 kB, `vendor-charts` 325.45 kB, `vendor-excel` 429.02 kB, no circular-chunk warning.
- Cloud drives: `import src.app` PASS (it raised `ImportError: cannot import name 'get_current_user'` before the fix); `compileall src` PASS; FastAPI `TestClient` — `/api/cloud/providers` 200 listing google/dropbox/onedrive, every authenticated route 401 without a session, bogus OAuth `state` 400, signed state round-trips and rejects tampering/expiry. No provider was actually connected (no OAuth client ids) and no cloud file was ingested.
- `npx tsc -b --force` and `npm run build` in `frontend/`: PASS with the cloud picker (entry 44.43 kB, gzip 13.42).
- `cd frontend && npm run deploy`: PASS — `atlas-ppc-ai` version `de80c954-6bfd-4d46-bdca-ffe89f329c0f`; production `/`, the entry chunk, `vendor-*`, the lazy `OverviewTrendChart` chunk, CSS, logo and woff2 all answer 200. Not viewed in a browser.

## Next
- Set `GMAIL_APP_PASSWORD` (or `SMTP_PASSWORD`) in `.env` and Render env vars.
- Run `support_tickets` / `support_ticket_events` DDL in the Supabase SQL Editor.
- Optional: page-by-page restyle audit (pages inherit new primitives but only Overview/Login/Layout were composed fresh).
