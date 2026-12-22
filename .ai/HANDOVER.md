# Handover

Updated: 2026-12-21

## Remaining page UI review applied (2026-12-21)
- Use the shared `Modal` from `components/ui.tsx` for any new dialog (Escape/backdrop close, focus restore, `aria-labelledby`). Tickets' local `Modal` is a thin wrapper around it.
- Toggle groups should use `.seg` + `.seg-btn` + `aria-pressed`; no sky-* classes in the upload flow; page loads use `PageSkeleton`/`Skeleton`; `ErrorNote` gets `onRetry` when a query can refetch; `EmptyState` gets one action.
- Changes committed and pushed to `origin/main` by user request: `ui.tsx`, `Tickets.tsx`, `Tna.tsx`, `TnaWorkspace.tsx`, `Uploads.tsx`, `StageDashboard.tsx`, `CutToPack.tsx`, `ClientOrderCheck.tsx`, `Contacts.tsx` + rebuilt `frontend/` root assets. No deploy done.
- Verified: `npx tsc -b --force` PASS, `npm run build` PASS. Not viewed in a browser — check dialogs, filter/segment toggles, empty states and error retries with data.

## Production UI/UX pass (2026-12-21)
- Design rules now in force: one accent (`accent` teal) per view; no gradient text, gradient buttons, gradient panel heads, glass cards, blur orbs or lift-on-hover; no `backdrop-blur` on sticky surfaces. Keep the teal-tinted `slate` scale as the only gray family — do not add Tailwind's default blue-grey slate or a second accent.
- `KpiCard` tone is a 3px left rail from `KPI_LINES` in `components/ui.tsx` (`default`/`good`/`warn`/`bad`). To add a tone, add it there, not as a new gradient.
- `.text-grad` still exists as a class name (call sites kept) but is now a solid `#0a3d36`. Prefer plain `text-ink` in new work; do not bring the gradient back.
- Layout shell: skip link is the first child of the root div and targets `#workspace` on `<main>`. The horizontal mobile pill nav was deleted — the Menu panel (`id="mobile-nav"`) is the only mobile nav. Do not re-add a second mobile nav.
- Before shipping UI work: `cd frontend && npm run build` (publishes into the tracked root). `npx tsc -b --force` is the quick typecheck.
- Verified at 1440px only (login, shell, error state). Orders/Tickets/Uploads/TNA/stage pages were not individually restyled or browser-checked — that is the next UI task if wanted.
- Local browser note: `agent-browser screenshot` needs `--full` (not `--full-page`), and entrance animations mean the first capture can look blank — wait or retake before concluding an element is missing.

## Upload flow: accuracy fixes + automatic graph (2026-12-20)
- User uploads the three workbooks: run `.venv/Scripts/python.exe backend/scripts/flow_upload.py`, open http://127.0.0.1:8765, choose the three files. It saves them under `data_flow/uploads/<stamp>/`, rebuilds everything and opens `/report` (the interactive HTML). One CLI run also works: `.venv/Scripts/python.exe backend/scripts/data_flow_tracker.py --files f1 f2 f3 --out data_flow` or `--folder "reference file"`. The tracker now writes `order_flow_tree.html` automatically after flow_map.json.
- HTML report tabs: Order flow (click/search order) and System summary (KPIs, stage funnel, all sheets table, notes).
- Accuracy rules: Shortage block 1 uses `data_end: 3`; order rows without a digit are not orders (kept in records, counted in `records_without_order`); channel suffix stripping in `normalize_order`; `order_keys()` expands 9214 TO 9216 ranges; `data_rows` excludes all header rows.
- Verified: tracker exit 0, py_compile PASS, upload run_build/POST paths PASS, agent-browser tab + order click PASS. Not checked: real browser upload of 7 MB files through the HTML form itself (server POST path tested separately).

## Reference-workbook data flow tracking (2026-12-20)
- `backend/scripts/data_flow_tracker.py` maps all sheets of the three workbooks in `reference file/` into the flow chain Yarn -> YD -> YD-Wvg -> FDFP -> Factory plan and writes `data_flow/flow_map.json`, `data_flow/DATA_FLOW.md`, `data_flow/sheet_flow_tracking.xlsx`.
- Re-run after the workbooks change: `.venv/Scripts/python.exe backend/scripts/data_flow_tracker.py --folder "reference file" --out data_flow`. The .xlsb workbook with an .xlsx name needs pyxlsb (already in .venv).
- Sheet quirks encoded in the specs: `Shortage` two blocks (row 1 design block + row 4 order block), `Roll ` three side-by-side blocks, `A5 -NEW` uses `PLAN QTYS`, `Washing` delivered = `Washing rec mtr`, FDFP/YD-FDFP balance = second `Balance To Receive`, Yarn has no qty column.
- Dashboard/empty sheets (not order data): Dash YD, Dash Wvg, Sum, Dash Borad, SUMMARY, Sheet1, Sheet2, Sheet2 (2), Sheet4, and the `Roll ` ageing tracker.
- Order graph: open `notebooks/order_flow_tree.ipynb` (run cells; click an order in the embedded HTML panel) or open `data_flow/order_flow_tree.html` directly. Logic is in `notebooks/order_flow_graph.py` (`load_flow_map`, `build_flow_tree`, `tree_to_text`, `draw_tree`, `build_html`, `write_html_file`, `llm_summary`). Regenerate the HTML with `.venv/Scripts/python.exe notebooks/order_flow_graph.py`.
- Status rules: complete (delivered >= ordered or balance <= 0), in progress, ordered-not-delivered, recorded (Yarn/OCR/trackers with no qty), in plan (factory plan), not recorded. Order rows in `flow_map.json` carry `stage_sheets`, `stage_rows`, `stage_status`.
- Not connected to the backend API or frontend; no app code changed. If a UI flow view is wanted, expose this payload through a new router/page.

## Light sea-glass theme (2026-12-16)
- Tokens in `frontend/tailwind.config.js` (`sea` scale, `accent` teal #0f8a74, `accent2` sky #2f9bc7, `accent3` amber #d98a1f, `brand` light #eef8f4, light `brand-grad`, sea-tinted shadows) and `frontend/src/index.css`. Change tokens first; pages inherit them.
- Sidebar and login hero are light now (`Layout.tsx`, `Login.tsx`); `brand` is a light surface, so never pair `bg-brand` with `text-white` (use `bg-accent`/dark `bg-ink` instead).
- Charts use sea/sky/amber/soft-rose (#1fa58e, #5bc0e0, #e0a03a, #e2606f, #2fa690) in each chart file under `pages/`.
- Build: `cd frontend && npm run build` PASS (republished `frontend/` root assets). Not browser-checked; verify light sidebar, login hero and chart contrast on desktop and mobile. Committed on `main` and pushed.


## Current system structure and design (2026-12-14)
- Deploy: frontend built with Vite (lazy routes, per-page chunks; `npm run build` republishes into tracked `frontend/` root via `scripts/publish.mjs`); the Git-connected Cloudflare build serves `frontend/` root. Backend is a Python Worker (`backend/worker.py`, `wrangler.toml`), routes under `/api/*`; Supabase Postgres via `backend/src/supabase.py` (PostgREST) and a Redis fact cache.
- Three-person contacts portal: `buyer_contacts` (+`person_type`, `department`), `contact_buyers(contact_id, buyer_key)` with `buyer_key = upper(normalize_text(buyer))`; CSV import `POST /api/contacts/import?type=internal|client|merchandiser`; shared order payload helper `backend/src/services/orders.py` (`order_payload` with buyer re-check, `link_payload`, `buyer_order_list`). Client session: `POST /api/portal/access` (PO+email -> stateless HMAC token {email, buyer_key, buyer, exp=+7d}), `GET /api/portal/session`, `GET /api/portal/session/order?order_key=`, `POST /api/portal/session/order/queries?order_key=`; read-only `GET /api/portal/preview?order_key&buyer_key`; merchiser: `GET /api/merchandiser/context`, `GET /api/merchandiser/orders?buyer_key=`, `POST /api/merchandiser/send-access {buyer_key}`. Token links unchanged.
- Frontend: shared `PortalOrderView` (pages/Portal.tsx) used by token mode, session mode (with query raising) and read-only preview; public `/portal` entry (PortalEntry) with session token in localStorage `atlas-portal-session`; `/client-view` (ClientView); Contacts CSV import panel, Type + Buyers columns, type filter; all lazy routes also in `lib/prefetch.ts`.
- Fixed (2026-12-14): ClientView/PortalEntry show an error message instead of an endless Loading when the context/session query fails (e.g., 401 without login).
- Verified: backend compileall + `import src.app` + openapi route sweep PASS; `npm run build` PASS (759 modules, 29 files). Owed: schema.sql additive migration in Supabase SQL editor, backend Worker deploy, live browser check.

## Login page client check (2026-12-14)
- `/` (the login gate) now opens on the client tab. `pages/Login.tsx` holds the tabs + staff form; `components/ClientOrderCheck.tsx` holds the whole client flow. Do not add a second PO lookup elsewhere — edit that component.
- Auth for clients is the existing portal session: `POST /api/portal/access` (PO + registered client email) then Bearer token calls. No login, no Supabase account. The token lives in localStorage `atlas-portal-session` via `lib/portalSession.ts`; `PortalEntry` uses the same helpers, so `/portal` picks up the session started on the login page.
- The snapshot is a summary only. Full tables (stage rows, SKUs, raise query form) stay in `PortalOrderView` at `/portal`. If you add a field to the login snapshot, take it from the same `PortalPayload` the portal uses.
- Animation rule still applies: only existing one-shot utilities (`ring-arc`, `stagger-in`, `spark-path`/`spark-area`, `Progress`). Do not add loops or a library.
- Build: `cd frontend && npm run build` PASS (entry `index-DtvDawzy.js`). Not browser-checked; verify the login tabs, one successful PO lookup and the chart values against the live portal.

## Staff name + role menu (2026-12-14)
- One people table: internal staff live in `buyer_contacts` with `person_type='internal'`, `contact_name`, `department` and the new `role` column (`''`, coordinator, merchandiser, buyer, client). Do not add a second profile table; the reuse keeps the Contacts page and the header in step.
- `GET /api/profile` (`routers/profile.py`) resolves the bearer email through `profile_for_email()` and returns name + role. The role now comes from Supabase, so `RoleContext` sets `locked: true` for signed-in users and `Layout` hides the role picker. The picker and `atlas-role` localStorage remain for local no-auth sessions only.
- Safe default: no row or no role -> `buyer` (view only). The sidebar says "not listed" so the user knows to ask a coordinator.
- Apply `backend/sql/staff_roles.sql` in the Supabase SQL editor (re-runnable), then set the role per email with the `update ... where lower(email) = lower('…')` template (step 4) in that file. Deploy the backend before the frontend, else `/api/profile` 404s and everyone reads as buyer.
- The live database never had the three-person contacts migration: `buyer_contacts` had no `person_type`, `department` or `role`, and `contact_buyers` did not exist. The script is now self-contained (columns, checks, indexes, `contact_buyers`) because a statement that names a missing column aborts the whole Supabase run. Do not add `on conflict` to it: the unique index `(person_type, lower(email))` may not exist yet.
- `profile_for_email()` falls back to a select by email alone when the `person_type` filter raises, so the header still shows a name and the safe buyer role before the migration runs.
- Build: `cd frontend && npm run build` PASS (entry `index-DnFzeEbu.js`). Not browser-checked.
- Pushed 2026-12-14 as `d3caed1` (frontend ships on push; the Worker needs `wrangler deploy` before `/api/profile` answers).

## Staff roles + admin page (2026-12-14)
- One role list lives in `backend/src/services/contacts.py#STAFF_ROLES` and in the SQL check constraint. Change both together: admin, ppc_general_manager, ppc_senior_manager, management, ppc_manager, ppc_executive, merchandiser, buyer, client, viewer. `coordinator` is retired (SQL maps it to admin).
- Default is viewer, everywhere: `DEFAULT_STAFF_ROLE` (backend), `profile.py` DEFAULT_ROLE, SQL column default, `FALLBACK_ROLE` (frontend). A new sign-in with no row must stay read only.
- Menu permission is `ROLE_SECTIONS` in `frontend/src/auth/RoleContext.tsx`; Section ids must match the `SECTIONS` ids in `Layout.tsx` (workflow, execution, stages, tna, data, admin). `isAdmin` gates the new Administration > Staff & roles link and page.
- `/api/staff*` is admin only through `routers/staff.py#require_admin` (local and API-key sessions pass). Do not move role writes to `/api/contacts`: that route is open to every write role.
- A user created in Supabase Authentication has no row in `buyer_contacts`. Two ways write one: the first profile read (`routers/profile.py#_register_first_sign_in`) adds a viewer row, and the admin button `Import sign-in users` calls `POST /api/staff/sync`, which reads `GET /auth/v1/admin/users` with the service key. Keep the sync cheap: `SYNC_LIMIT = 20` rows per run, so the Worker stays under the subrequest cap.
- Assign roles on `/staff-roles` (add by sign-in email, then change the role in the row). A person must reload the page to get the new menu, because `useProfile` is cached for 5 minutes.
- SQL: `backend/sql/staff_roles.sql` drops and re-adds the role check constraint, maps `coordinator` to admin, sets the default to viewer and adds `contact_buyers`. Step 5 makes the first admin; steps 6 adds a person with no row.
- Build: `cd frontend && npm run build` PASS (entry `index-CvTjx4tm.js`), backend compileall + openapi PASS. Not browser-checked; not committed or pushed as of writing.

## Overview interactions (2026-12-14)
- `Overview` keeps every filter in component state; nothing here refetches. If you add a filter, use `.seg` / `.seg-btn` (selected = `aria-pressed="true"`) and keep one `Clear filters` action for the empty case.
- `OverviewTrendChart` accepts `metric: "qty" | "orders"`; do not add a second chart for orders — pass the metric.
- The watchlist timing chips, buyer `select` and the Top buyers buttons all write the same `watchBuyer` state, so the list and the buyer panel stay in step. Keep them in sync rather than adding a second filter variable.
- Stage rows are disclosure buttons (`aria-expanded`) that open a small detail grid with a link to the stage view. Do not turn the row itself back into a link.
- The signal board thickens the hovered arc through local `active` state; keep it pointer-only and keep the draw animation one-shot.
- Build: `cd frontend && npm run build` PASS (entry `index-g0UaDsic.js`). Not browser-checked; verify the toggle, the filters, the expanded row and the arc highlight.

## Overview signal board (2026-12-14)
- `frontend/src/components/OverviewAlertAnimation.tsx` is presentation only: the page passes `orders`, `overdueOrders`, `dueIn7Days`, `openTasks`, `overdueTasks`, `criticalHighOpen`, `likelyMissed`, `portalCapOrder`/`portalCapCount`, `mailConfigured`, `hasData`. Keep it fetch-free; derive new signals on `Overview` from existing hooks.
- Three arcs use radii 72/56/40 in a 180×180 viewBox and the `.signal-arc` utility (`ring-draw` from `--circ`, delay `--d`). Do not give it an infinite animation; the reduced-motion block sets `animation: none`.
- The alert count in the middle is the aggregate of the six booleans. Portal-cap order comes from `worstPortalOrder()` and likely-missed queries from `queryPrediction()` in `lib/insights.ts` — reuse those, do not re-implement age maths.
- Placement: full-width card between `FlowStrip` and the KPI grid. Existing mail/TNA/query alert banners are unchanged.
- Build: `cd frontend && npm run build` PASS (entry `index-D79ZI0a8.js`). Not browser-checked — verify the arcs draw once, then settle on the real score.

## Three-person contacts portal (2026-12-12)
- Contacts: `buyer_contacts.person_type` (`internal|client|merchandiser`) + `department`; `contact_buyers(contact_id, buyer_key)` maps contacts to buyer keys (`upper(normalize_text(buyer))`); unique index `(person_type, lower(email))`; idempotent additive migration in `schema.sql` (run in Supabase SQL editor before deploy). `list_contacts(person_type?, buyer?)`, `create_contact` with new fields, and `POST /api/contacts/import?type=…` (multipart CSV, per-type required fields, skipped rows + zero-order warnings).
- Portal: shared order-payload helper in `backend/src/services/orders.py` (`order_payload` with buyer re-check, `link_payload`, `buyer_order_list`). New session flow: `POST /api/portal/access` (PO+email → stateless HMAC token, generic 401 + Redis abuse guard 10/15 min), `GET /api/portal/session`, `GET /api/portal/session/order?order_key=`, `POST /api/portal/session/order/queries?order_key=`, and read-only `GET /api/portal/preview?order_key&buyer_key`. Token links unchanged.
- Merchandiser: `GET /api/merchandiser/context`, `GET /api/merchandiser/orders?buyer_key=` (buyer must be handled), `POST /api/merchandiser/send-access {buyer_key}` (client contact emails; mailer send counts, never hard-fail).
- Frontend: shared `PortalOrderView` in `pages/Portal.tsx` (raise form optional, refresh via `onRefresh`); public `/portal` entry (`pages/PortalEntry.tsx`, token in localStorage `atlas-portal-session`); `/client-view` (`pages/ClientView.tsx`) for the merchandiser preview + send-access; Contacts CSV import panel, Type + Buyers columns, type filter; routes/prefetch/Layout nav updated. `authHeaders` no longer overrides a caller-supplied `Authorization`.
- Verified: backend `compileall` + `import src.app` + openapi route sweep PASS; `cd frontend && npm run build` PASS (759 modules, 29 files). Owed: schema migration in Supabase, backend deploy, browser check.
- Fixed: `pages/ClientView.tsx` and `pages/PortalEntry.tsx` no longer show an endless Loading when the merchandizer/session query errors (e.g., 401 without login); they render an error message instead.

## All-section UI pass (2026-12-12)
- `PageHeader` now takes `step` and `source`. Use `step` on every workspace page so the six-step rail shows where the page sits: `data` → `orders` → `stages` → `tna` → `support` → `client`. Use `source` for one plain line about the data behind the numbers. Both are optional; do not invent new step ids without editing `FLOW` in `components/ui.tsx`.
- `FlowStrip` is links only, no state. `FactGrid` is the standard label/value tile block — prefer it over hand-built `border bg-white` boxes.
- New tables should use `table-base` (sticky head, hairline rows, hover only under `hover: hover`). Dialogs use `rounded-panel border-line bg-paper shadow-drawer` over `bg-brand/40`.
- Build after any frontend change: `cd frontend && npm run build` (publishes into the tracked root).
- UI pass pushed 2026-12-12 as `07a86fb`; production `/` confirmed serving entry `index-CIj8j65p.js`. The backend half (contacts, queries, portal, merchandiser routes, schema) is still local only — commit and deploy it before trusting the client view and portal access in production.

## Motion + ui-skills pass (2026-12-12)
- Motion is still dependency-free. `components/motion.tsx#CountUp` is the only JS animation: one `requestAnimationFrame` tween, cancelled on unmount, and the final value is printed in an `sr-only` span. CSS utilities in `index.css` (`stagger-in` + `--d`, `line-mask`, `ring-arc` + `--circ`, `spark-path`, `spark-area`) all run once — do not add infinite loops; `baseline-ui` (installed at `~/.agents/skills/baseline-ui`) requires pausing off-screen loops.
- Rules taken from that skill: animate only `transform`/`opacity`, interaction feedback ≤200ms, hover styling behind `@media (hover: hover)`, `text-balance` on headings and `text-pretty` on body, every empty state carries one action, one accent per view, no decorative gradients or glows.
- `Progress` uses a mount gate plus `transitionDelay` so a value change still animates. Do not convert it to a keyframe with a `--to` variable; the finished animation would not follow later data updates.
- `KpiCard` extra props (`count`, `format`, `meter`, `delay`) and `EmptyState.action` are optional. Keep new primitive props optional so older pages keep compiling.
- Root `frontend/assets/*` were republished (29 files, entry `index-B7oHMPnj.js`). Run `npm run build` after any frontend source change — the Git deploy serves the root copy, not `dist/`.

## Mail health / charts / alerts / predictions (2026-12-12)
- Mail status: `GET /api/health/mail` (`backend/src/routers/health.py`) is the single source — `smtp_configured` mirrors `mailer.smtp_configured()` (SMTP host or HTTP mail API). Frontend: `useMailHealth` + `AlertBanner` (`components/ui.tsx`); banners render on Overview and the Support shell only when `smtp_configured=false`. `TicketMeta.mail_configured` still exists for the ticket desk text.
- Charts stay recharts + lazy-module-only: `pages/TicketCharts.tsx`, `pages/QueryVolumeChart.tsx`, `pages/TnaOverdueChart.tsx` are `React.lazy` chunks — never import recharts from `Overview`/`Tickets`/`Tna` directly. Ticket/Tna charts aggregate the *loaded/filtered* rows and are labelled as such; Overview query chart aggregates `useQueries()` (≤500 rows server-side).
- Rule-based predictions live in `frontend/src/lib/insights.ts` (no ML, no backend change): ticket/task due<today → "Predicted overdue", due ≤2d → "At risk"; query Open ≥2d → "Likely missed SLA", 1d → awaiting ack. Portal cap mirrors backend `PORTAL_OPEN_QUERY_CAP=20`; warning at ≥16 open (80%) per order.
- RefreshButton now covers every data page including Uploads (missed at `83e94e4`). Login/portal-detail modals intentionally have none.
- Build/verify for this change: `npm run build` PASS (entry `index-BheVh49T.js`) + backend `compileall` + TestClient mail-health 200. Deploy: frontend via push (Git-connected publish of root assets); backend Worker needs `wrangler deploy` for the new route — until then `/api/health/mail` 404s in prod and the banner simply does not render (hook has `retry:0`, fails silent).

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
- **Two deploys serve the same Worker.** `npm run deploy` (wrangler) serves
  `dist/`, but a Git-connected Cloudflare build also runs ~90 s after every
  push and publishes the `frontend/` **root** — tracked files only, which is
  why `.gitignore`d assets 404 there. That is the deploy users see.
- `frontend/index.source.html` is the Vite entry (rollup `input.index` in
  `vite.config.ts`); root `frontend/index.html` is published output.
  `npm run build` runs `scripts/publish.mjs`, which mirrors `dist/index.html`
  → root `index.html` plus `assets/`, `fonts/`, logo and favicon. The outputs
  are tracked on purpose — they are what the Git deploy serves — so rebuild
  and commit them whenever the frontend source changes.
- A dev middleware rewrites `/` to `index.source.html`, so `npm run dev` still
  works; opening the root `index.html` directly is not the dev path.
- Never let a build read a page it just wrote: that self-referential build is
  how the bundle regressed to `19 modules` with chained chunk names.
- `dist/` is only the local build cache (git-ignored).
- `frontend/vite.config.ts` splits vendor chunks by package name; the Overview
  chart is the lazy `pages/OverviewTrendChart.tsx`, so recharts must be imported
  only from lazy modules, never from `Overview.tsx` directly.

## Free-tier upload safeguards (2026-12-10)
- Adapted the pasted Render/Supabase daily-ingest workflow; did NOT adopt its `psycopg` COPY/`/tmp`/BackgroundTasks design — incompatible with the primary Cloudflare Python Worker, and `upload_batches` already is the job-status table (no separate `upload_jobs`/Realtime needed).
- `MAX_UPLOAD_BYTES` (default 45 MB) enforced before reading/parsing in `routers/uploads.py` (`/preview`, `/excel` -> 413) and in `Uploads.tsx#choose`.
- `ingest.prune_upload_logs()` runs after each ingest: auto-fails `processing` rows older than `STALE_UPLOAD_HOURS` (2h) and deletes `failed` rows older than `UPLOAD_LOG_RETENTION_DAYS` (7d). Completed rows are kept (fact tables FK-cascade from them). Index `idx_upload_batches_status_created` added to `schema.sql` — run it in Supabase.
- `main.tsx` fire-and-forget pings `/api/health` on load to wake a sleeping Render instance.
- Browser batch stays 500 rows (schema caps `/batch` at 1000); server chunk stays 500 — the pasted 2500-row COPY chunk doesn't apply to PostgREST inserts.
- Deployed: API `cb9f60d0`, frontend `654b1701`.

## Upload crash fix (2026-12-10)
- `backend/src/services/ingest.py`: unreadable workbooks raise `ValueError`
  (clean 400), not raw openpyxl exceptions (was bare 500); multi-sheet
  ingests skip sheets that fail header detection and fall back to the first
  sheet carrying an order/design header instead of failing when sheet names
  drift; header errors list the headers found. `routers/uploads.py` maps any
  unexpected parse exception to a friendly 400.
- `frontend/src/pages/Uploads.tsx`: browser-mode header detection mirrors the
  server (order/design + qty/buyer) instead of "first row with >=3 cells",
  which picked banner rows and crashed batch uploads.
- Deployed: API `95ab9247`, frontend `10b32909`. Local proof (stubbed DB,
  `AUTH_REQUIRED=false` TestClient): garbage file -> 400 on both endpoints;
  `samples/YD DASHBOARD TEMPLATE.xlsx` previews and ingests (rows=8,
  skipped=3) via fallback. Prod: `/api/health` 200, unauthenticated upload
  401 (auth runs first). Still unproven: a signed-in real workbook upload
  against the prod DB.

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

## 'Check backend' views = Worker subrequest cap (2026-12-10)
- Exact user-visible string: `Cannot reach the API at https://api.atlasppcworkflow.dpdns.org. Is the backend running?` (`frontend/src/api/client.ts`, network-failure branch) rendered by `ErrorNote` (`Could not load this view` + message) and `ModulePage` (`Dashboard unavailable`). Non-JSON gateway errors previously surfaced as bare `Request failed (503)` / `error code: 1102` statusText.
- Live root cause (probed): heavy endpoints (`/api/modules/*`, `/api/analytics/stages`, `/api/meta/filters`, `/api/tna/workspace`, cut-to-pack) 502/503 Cloudflare `error code: 1102` / `Too many subrequests by single Worker invocation` — `paginate=True` full-table scans blow the free-plan 50-subrequest cap. `/api/cache/status` = `enabled+connected, ready=false, 0 pages`: the Redis fact cache was never warmed, so everything falls back to live scans. Fix owed: signed-in `POST /api/cache/warm` for both tables then `/finalize`; keep `REDIS_READY_TTL_SECONDS` ≥ `REDIS_PAGE_TTL_SECONDS` (finalize now uses the page TTL).
- Frontend fixes (built locally, entry `index-pzEC7O6-.js`, NOT deployed): `client.ts` retries a 401 once after refreshing the token cache, 60 s request timeout, plain 1102/5xx messages; `ErrorNote`/`ModulePage`/`Overview` Retry buttons; `supabase.ts` resets a failed chunk promise; `AuthContext` clears the token cache on auth change/sign-out and unblocks boot on chunk failure.
- Still owed: push + deploy, signed-in browser check, real upload re-check (null-body path unchanged — `uploadForm` still rejects with plain `ApiError` detail, no stack), then the cache warm above.

## Frontend latency (2026-12-10)
- Supabase JS is LAZY: use `getSupabase()` from `lib/supabase.ts` (dynamic import, cached promise/client) — never statically import `@supabase/supabase-js` in eager modules, or Vite re-preloads `vendor-supabase` (59.6 KB gzip) on every page. Type-only imports (`import type`) are fine. Current eager first paint ≈105 KB gzip (was ≈164 KB).
- Mutations invalidate scoped query families via `useScopedInvalidate` in `api/hooks.ts` — do not reintroduce blanket `invalidateQueries()` except for full ingest (`useUploadExcel`).
- Search inputs should use `useDeferredValue` (pattern in `Orders.tsx`) so typing doesn't fire a request per keystroke.
- Paint rules: no `backdrop-blur` on sticky/scrolling surfaces, no fixed full-viewport overlays, progress bars use `scaleX` not `width`, KPI hover uses border/translate only (no large-blur shadow transitions).
- Geist woff2 is preloaded in `index.source.html`; Geist Mono is not (minor text).
- Latency pass built locally PASS (`npm run build`, 750 modules), committed/pushed as `13e6af3`. Not browser-verified; verify prod preloads after the Git deploy lands.

## Master-plan (overall meeting) upload — permanent fix (2026-12-11)
- Symptom: overall/meeting workbook rows landed (5,300 in `fact_master`) but the batch showed `failed` and the whole site 503'd until a manual `warm_redis.py` run.
- `fact_cache.rewarm_master()`: on a completed master ingest the finish invocation rewrites only the LEAN master pages (1000 rows/page) and re-finalizes the marker with process counts preserved and `master_payload=0`. Do not extend it to payload pages: 22 pages × (fetch+SET) blew the 50-subrequest cap (live 1102 on finish). Master modules read master live (≤7 fetches) until the hourly scheduled rewarm restores payload pages. Budget guard inside; failure → marker dropped (old behaviour).
- Scoped invalidation: `analytics.clear_cache(master_only=True)` → `response_cache.invalidate(only=("filters","dashboard","stage-summary","workflow:pos:*","module:master","module:flow"))`. Deliberately NOT `workflow` (cold compute exceeds Worker CPU even warm — refreshed by the hourly off-Worker precompute) and never process-only payloads (`tna-workspace`, yarn/yd/greige/fdfp/sources, factory-plan). First cold hit on a fresh isolate may 1101 once; client retry + Redis re-cache recovers.
- Idempotency: `append_batch` stamps `payload._uoff=<client offset>` and deletes the batch+offset rows before insert, so a retried chunk replaces instead of duplicating. `finish_upload` treats `completed` as terminal — a late `failed` finish is ignored. Frontend `request()` retries transient network/502/503/504 ≤3× for GET/HEAD + `/api/uploads/*` only; `Uploads.tsx` never marks a fully-chunked sheet failed over a lost finish response (warns instead).
- Detection: `_detect_master_sheet` scans rows 1–10 of every sheet for ORDER NO+PO QTY+EX FACTORY+PROCESS (was row 2 only → first-sheet fallback risk).
- Automation: `.github/workflows/cache-rewarm.yml` hourly runs full `warm_redis.py` (pages + precompute) with repo secrets API_KEY/SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY; falls back to `--skip-precompute` if Supabase secrets are absent. Manual override unchanged.
- Worker versions this session: `19014a1d` (lean-only rewarm), `271f16f4` (lean flow), `57b4ba55` (scoped set final).

## Reminders
- Loading/cache ops (2026-12-11): prod Redis fact cache is warmed (lean + payload-variant pages, 24h TTL) and module/workspace payloads precomputed via `POST /api/cache/response` + `/response-parts` (chunked >60KB). AUTOMATIC now: master ingests rewarm lean pages in-Worker (see master-upload section); `.github/workflows/cache-rewarm.yml` rewarms + precomputes hourly. Manual override: `python scripts/warm_redis.py --base-url https://api.atlasppcworkflow.dpdns.org` (needs `API_KEY` in `backend/.env`). `fact_master` holds 5,300 rows since 2026-12-11 — Orders working (total 811, 41 buyers). Never `python -c "..."` multiline in `run: |` (see keep-warm bullet below).
- Keep-warm workflow (`.github/workflows/keep-warm.yml`, fixed & pushed 2026-12-10): never use `python3 -c "..."` multiline inside `run: |` — GitHub YAML parse fails (0 jobs). Use quoted heredoc `<< 'PYEOF'` to a temp file; in-file lines carry the block indent (10 sp) so YAML dedents `PYEOF`/Python to shell col 0. Repo secrets `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `ALERT_EMAIL` set by owner 2026-12-10; cron `*/5 * * * *` is GitHub's minimum interval. Verified: pushed `c1f5825`, dispatch run `48548905504` success with real SMTP alert sent — but the runner's ping got 403 (local curl = 200), so scheduled runs may email every 5 min until UA/Cloudflare handling for runner IPs is fixed.
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` and `.kilo/` intentionally left uncommitted.

## Keep-warm workflow fixed (2026-12-11)
- Root cause: pre-c1f5825 keep-warm.yml invalid YAML (python3 -c block scalar) -> every push run rejected pre-startup. c1f5825 heredoc fixed parse; dispatch then failed on Cloudflare 403 bot-check from GitHub runner IPs (false DOWN + alert email).
- Fix commits 7934764 + ac1f629: 5x retry loop, browser UA, 403 treated as UP, SMTP timeouts + continue-on-error, concurrency guard. Verified: dispatch 48695156046 success (HTTP 200 first attempt).
- Note: no `schedule` runs observed in run history as of 2026-12-11; only push/dispatch. Scheduled runs need the workflow on default branch (it is) - watch next 5-min window.
- Uncommitted backend/frontend work present in tree was left untouched by these CI-only commits.

## Changed files (2026-12-11 master-upload fix)
- `backend/src/services/fact_cache.py` (rewarm_master), `response_cache.py` (scoped invalidate + srem), `analytics.py` (clear_cache master_only), `ingest.py` (sheet scan, chunk idempotency, finish guard, refresh routing), `modules.py` (lean flow), `redis_cache.py` (srem), `scripts/warm_redis.py` (retrying request helper, from prior session).
- `frontend/src/api/client.ts` (transient retry), `frontend/src/pages/Uploads.tsx` (finish separation) + rebuilt tracked assets in `frontend/` root.
- `.github/workflows/cache-rewarm.yml` (new), `.ai/STATE.md`, `.ai/HANDOVER.md` (this file).

## Verification
- Stub tests PASS: finish completed-guard + master refresh wiring; chunk `_uoff` stamp/pre-delete; scoped invalidation preserves tna-workspace; rewarm budget allow/deny; master sheet signature scan; lean flow buckets + washing split + payload fallback. `compileall` + `import src.app` PASS; `npm run build` PASS.
- Live drill PASS: dummy master batch — duplicate chunk retry kept 2 rows; finish 200/~8s with cache `ready:true` age≈2s immediately; late failed-finish left batch `completed`; cleanup finish rewarm restored buyers=41 (TESTBUYER gone). Full sweep: health/cache/filters/stages/dashboard/workflow/modules/workspace/orders(q=10884) all 200.
- Cold-compute map measured live: filters/stage-summary/workflow:pos cold-OK; dashboard/module:master/flow cold-OK warm-isolate (first hit may flake); workflow cold-dead → excluded from scoped invalidation, refreshed hourly off-Worker.

## Next action
- DONE 2026-12-11: committed/pushed `bd320f0` (+ UA fix `451eb5f`); `cache-rewarm.yml` dispatch run `48738076642` SUCCESS (full pages + precompute from GitHub runner; first attempt `48737655197` failed 403 — warm script now sends a browser UA). Hourly schedule takes over from here. User-side: next real overall-meeting upload needs no manual rewarm; if a sheet ever flags "loaded but unconfirmed", check Recent uploads before re-uploading.

## Gmail activation (2026-12-14)
- Code pushed and Worker deployed. Activation pending: user must set three Gmail wrangler secrets (do not share values in chat) and run npx wrangler deploy, then check /api/health/mail for via gmail_api.

## Gmail live mail ON (2026-12-14)
- Done: three Gmail values saved in backend/.env (local only, git-ignored) and set as Worker secrets; worker.py _ENV_KEYS now includes Gmail/SMTP/mail keys; Worker deployed (8c99904c). Live /api/health/mail shows via:gmail_api; test mail logged status sent.
- Next: user checks inbox for the test mail; publish the OAuth app in Google Cloud Console (else refresh token expires ~7 days); delete placeholder name@company.com admin row in buyer_contacts (Table Editor); confirm header shows Admin + sidebar Administration -> Staff & roles after sign-in (Ctrl+F5).

## Branding pages live (2026-12-14)
- Done: privacy/terms/support pages + 120px logo committed a786958, live 200 verified. Next: user pastes Branding values (in chat reply), saves, publishes app; screenshot any Google error. If token later invalid_grant after 7d in Testing, re-run gmail_token.py + set-gmail-secrets.ps1. Delete placeholder name@company.com admin row; check inbox test mail. STATE/HANDOVER over 4KB budget - append-only for now, rewrite needs user-approved concise pass.

## Ticket create fix (2026-12-14)
- Cause: synchronous Gmail send inside POST /api/tickets after the DB insert; a Worker timeout there dropped the HTTP response, so the browser showed "Cannot reach the API" + CORS. The ticket itself saved (see TKT-D0BDFD).
- Fix: mail moved to BackgroundTasks (create/tag/transition); global exception handlers in app.py return JSON with CORS headers on any error. Response email_results status is now "sending" until the background log lands.
- Verified live with scripts/live_ticket_smoke.py: create 200 in 5.6s, background mail sent to supportatlasppc@gmail.com. User: hard-refresh (Ctrl+F5) and retry; ignore chrome-extension://invalid/ console lines (browser extension noise).

## Tagged direct mail (2026-12-14)
- Old ticket mail is unchanged (department To + tagged CC). Each tagged official now also gets a direct mail (To = that person) with a "you are tagged, please help address this issue" line. No duplicate when dept mail is empty (first tagged is To, rest direct). Verified live: TKT-4EC460 -> sent rows for department and tagged person.

## Sidebar scroll + drag re-order (2026-12-14)
- Sidebar fixed height with own scroll (sticky h-dvh aside, nav min-h-0 overflow-y-auto, thin dark .sidebar-nav scrollbar). Each link has a grip handle: press it, drag within the same group to re-order; groups stay fixed; normal click still navigates. Order saves in localStorage atlas-sidebar-order. Build PASS (index-tQiBaBIJ.js). Not browser-checked.

## Sidebar v2 (2026-12-15)
- Done: Worker b04757a1 live; frontend index-9wSPxLa1.js live (46deac4 pushed).
- Pending (user): create public.app_settings in Table Editor (key text PK, value jsonb '{}', updated_at now(), updated_by text ''); browser test: group drag + reset as admin. Until table exists, per-browser order only.
- Rollback: git revert 46deac4 + wrangler deploy previous Worker version.

## 2026-12-15 - 1+2+3 live, awaiting user browser test
- Commit 2f3033d pushed; live entry flipped index-9wSPxLa1.js -> index-CTWUTS20.js (poll saw LIVE_OK on try 9).
- Files: frontend/src/components/Layout.tsx (badges, mobileOpen, mobile panel), frontend/src/pages/Overview.tsx (canTna/canData gating). Exclude untracked .kilo/plans/*.md from commits.
- Ask user: Ctrl+F5, test mobile Menu/search, red badges on Orders/TNA/Support, viewer role hides Raise TNA + Data in. Do not claim browser-verified until user confirms.
- Pending approval only: 4 collapsible menu groups, 5 simple Upload page, 6 rename Data in, drop 01-18 numbers.

## 2026-12-15 - Notification bell live, awaiting user browser test
- Commit 2775cda pushed; live entry flipped index-CTWUTS20.js -> index-BgAw0oli.js (second poll LIVE_OK on try 1).
- Files: frontend/src/components/Layout.tsx (bell, dropdown, seen keys), frontend/src/pages/Tickets.tsx (?ticket= deep link opens detail). Exclude untracked .kilo/plans/*.md.
- Bell shows only with data section. Seen state is per browser per email (localStorage), seeded silently first visit. Reply alert uses updated_at > created_at on tickets I raised; reply text itself is in ticket history on Support page.
- Ask user: Ctrl+F5, check bell near name (top-right), red count, click bell, click an item opens Support ticket, Mark all seen clears count, ask someone to update a ticket I raised and confirm bell shows again. Do not claim browser-verified until user confirms.
- Pending approval only: 4 collapsible groups, 5 simple Upload page, 6 rename Data in, drop 01-18 numbers.

## Login page explains the product (2026-12-17)
- `frontend/src/pages/Login.tsx` left hero panel now states what ATLAS does, the problem it solves (`PROBLEM`), and the six steps of the process (`STEPS`: Data in, Orders, Stages, TNA, Support, Client). The old decorative `RouteLine` and its `STEP_LABELS` were removed.
- A compact `lg:hidden` block above the tabs shows the same heading, problem and step names on mobile. Left panel scrolls inside `overflow-y-auto` so taller content fits small screens.
- Build: `cd frontend && npm run build` PASS (29 files published, entry `index-CzpuZP8_.js`). Not viewed in a browser.

## 2026-12-20 - Upload fix (uncommitted)
- `frontend/src/pages/Uploads.tsx`: skip "Dash*" sheets and sheets without strict order/design header in browser parse. Rebuilt `frontend/assets/` + `frontend/index.html`. Next: commit + push if user asks.
