# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Department Support Ticket System with optional deadline, higher-official tagging, and automatic `supportatlasppc@gmail.com` Gmail SMTP support. **Backend complete.**

## Current focus
- Frontend rebuild (design + performance) completed on top of the ticket work.

## Completed
- `frontend/tailwind.config.js`, `frontend/src/index.css`: new token set (warm paper `shell`, off-black `brand`, single sienna `accent`, `line`, `panel` radius 14px, tinted shadows, shimmer/fade-up/pulse-dot keyframes); restyled `.card`, `.table-base`, `.field`, `.btn-*`, plus `.chip`, `.ledger`, `.skeleton`.
- `frontend/src/components/ui.tsx`: rebuilt `PageHeader`, `KpiCard`, `Panel` (+ optional `eyebrow`), `Progress`, `Pill`, `Loading`, `ErrorNote`, `EmptyState`; added `Skeleton` and `PageSkeleton`. Export names kept so existing pages compile unchanged.
- `frontend/src/components/Layout.tsx`: new shell (248px dark rail, grouped nav with active rail + code numerals, `/` search, sticky translucent header showing current view, mobile chip nav, role switch).
- `frontend/src/App.tsx`: route-level `React.lazy` + single `Suspense` with `PageSkeleton`; only shell, login gate and portal stay eager.
- `frontend/src/lib/prefetch.ts`: hover/focus chunk prefetch, once per path.
- `frontend/src/main.tsx`: query defaults `staleTime 60s`, `gcTime 10min`, retry 1.
- `frontend/src/pages/Overview.tsx`: rebuilt value-first layout (split hero with completion ring + shipped/balance ledger, 4 KPI cards, watchlist table, "Act next" ranked action list derived from real fields, delivery-load chart, top buyers, stage completion, cut-to-pack).
- `frontend/src/pages/Login.tsx`: matching split-screen login (grid texture, hairline list, paper card form).
- Earlier ticket work: `backend/src/settings.py`, `backend/src/services/mailer.py`, `backend/sql/schema.sql`, `backend/src/schemas.py`, `backend/src/services/tickets.py`, `backend/src/routers/tickets.py`, `backend/src/app.py`, `frontend/src/pages/Tickets.tsx`, `frontend/src/api/*`, `frontend/src/lib/types.ts`.

## Verification
- `npm run build` (`tsc -b && vite build`) in `frontend/`: PASS after final edit. Chunks: shell 137.85 kB gzip, Overview 110.35 kB gzip (recharts), xlsx 143.08 kB, CSS 8.40 kB gzip.
- No visual/browser check run; layout not viewed.
- Backend `compileall`: PASS (earlier session).

## Next
- Set `GMAIL_APP_PASSWORD` (or `SMTP_PASSWORD`) in `.env` and Render env vars.
- Run `support_tickets` / `support_ticket_events` DDL in the Supabase SQL Editor.
- Optional: page-by-page restyle audit (pages inherit new primitives but only Overview/Login/Layout were composed fresh).
