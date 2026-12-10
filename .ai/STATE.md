# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Department Support Ticket System with optional deadline, higher-official tagging, and automatic `supportatlasppc@gmail.com` Gmail SMTP support. **Backend complete.**

## Current focus
- Upload feedback on Data in: real byte-level progress, speed and ETA (2026-12-10).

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
- Earlier ticket work: `backend/src/settings.py`, `backend/src/services/mailer.py`, `backend/sql/schema.sql`, `backend/src/schemas.py`, `backend/src/services/tickets.py`, `backend/src/routers/tickets.py`, `backend/src/app.py`, `frontend/src/pages/Tickets.tsx`, `frontend/src/api/*`, `frontend/src/lib/types.ts`.

## Verification
- `npx tsc -b --force && npm run build` in `frontend/`: PASS after the upload progress change (Uploads chunk 4.90 kB gzip, shell 139.36 kB gzip, CSS 8.58 kB gzip).
- No visual/browser check run (headless Chrome unavailable); the progress block and its ETA have not been seen rendering.
- Backend `compileall`: PASS (earlier session).

## Next
- Set `GMAIL_APP_PASSWORD` (or `SMTP_PASSWORD`) in `.env` and Render env vars.
- Run `support_tickets` / `support_ticket_events` DDL in the Supabase SQL Editor.
- Optional: page-by-page restyle audit (pages inherit new primitives but only Overview/Login/Layout were composed fresh).
