# ATLAS PPC AI — System Report

**Document type:** single-source technical overview
**Project:** ATLAS PPC AI (production-control analytics for a knit/garment factory)
**Repository folder:** `Ai agent/`
**Date:** 7 December 2026

---

## 1. Executive summary

ATLAS PPC AI turns the factory's daily Excel status workbooks into order-level
progress, stage dashboards, cut-to-pack reporting and a TNA (Time & Action)
workspace. It started as one 13,000-line Streamlit app running on a Windows PC.
It is now a two-part web product:

- `frontend/` — React 18 + TypeScript SPA, built with Vite, styled with Tailwind.
- `backend/` — FastAPI service that owns Excel ingest, analytics and TNA writes.
- Supabase Postgres — shared database, replacing the per-PC SQLite file.
- Cloudflare Workers — hosting for both halves.
- Supabase Auth — optional email/password login; the signed-in email is recorded
  on every TNA task, completion and upload.

The legacy Streamlit app is kept in `app/` as the reference implementation and
still runs locally. Nothing was deleted.

This pass also fixed the defects listed in §10, cut dashboard latency (§4.9),
added an in-app "Ask ATLAS" assistant (§4.10) and made the folder ready for a
first GitHub push (§12).

---

## 2. What the system does

### 2.1 Business problem

The factory plans orders (buyer, design, PO quantity, ex-factory date) and then
moves each order through yarn, yarn dyeing, weaving, greige fabric, fabric
dyeing/printing, washing, other processes and finally cut-to-pack. Each
department publishes a daily Excel status file. Planners need one place to see:

1. Which orders are late, due soon, or short of quantity.
2. How much has been delivered at each production stage.
3. What action each process owes another process, by when.
4. What changed and who changed it.

### 2.2 Main capabilities

| Capability | Default (Streamlit) | Current (web console) |
| --- | --- | --- |
| Order status report | Yes, filter by buyer/order/process/week | Yes, `/orders` + side panel |
| Yarn / YD / YD-Wvg dashboards | Yes | Yes, `/stages/:source` |
| Greige and FDFP dashboards | Yes | Yes, `/stages/:source` |
| Cut-to-pack dashboard | Yes | Yes, `/cut-to-pack` |
| TNA workspace | Ten process indices, SQLite-backed | Compact four-field form, Supabase-backed |
| Excel ingest | Read from `data/` on every rerun | Upload in browser or run one script |
| AI assistant | Yes, over `readme/` docs (`agno` + OpenRouter) | Yes, "Ask ATLAS" answers from live production data (OpenRouter, streaming) |
| Shared multi-user state | No (one SQLite file per PC) | Yes (Postgres + login) |
| Phone / tablet access | LAN only | Any browser |

---

## 3. Default (legacy) structure

### 3.1 How it runs

`launchers/atlas_ppc_ai.bat` starts:

```bat
.venv\Scripts\python.exe -m streamlit run app\atlas_ppc_ai.py
```

`launchers/atlas_ppc_ai_team.bat` serves the same app on the LAN at
`http://<PC-NAME>:8501` (`--server.address 0.0.0.0`). The PC must stay switched
on; there is no authentication.

### 3.2 Default components

```
Ai agent/
├── app/
│   ├── atlas_ppc_ai.py          # 13,199-line Streamlit app (single file)
│   └── experiments/
│       ├── csv_agent_app.py     # Pinecone + MiniLM CSV Q&A prototype
│       └── market_research_agent.py  # Gradio + Cohere web research prototype
├── modules/
│   ├── readme_knowledge.py      # index / search the readme/ folder (284 lines)
│   ├── readme_report.py         # fill the Excel dashboard template (414 lines)
│   └── tna_workspace_store.py   # SQLite TNA tasks + commitments (658 lines)
├── launchers/                   # .bat start scripts
├── data/                        # source workbooks (not committed)
├── readme/                      # documents indexed by the assistant
├── samples/                     # reference template + policy PDF
├── assets/atlas_logo.jpg
├── notebooks/                   # learning notebooks + FAISS vectorstore
├── archive/                     # superseded app versions and old launcher
└── requirements.txt             # Streamlit, pandas, openpyxl, agno, …
```

### 3.3 Default data flow

```
data/*.xlsx ──► pandas loaders (on every Streamlit rerun)
                     │
                     ├─ OVER ALL MEETING FILE.xlsx      → master order frame
                     ├─ YD fabrics status.xlsx          → Yarn / YD / YD-Wvg
                     ├─ GREIGE FABRIC STATUS.xlsx       → greige fabric
                     ├─ FDFP STATUS.xlsx                → dyeing / printing
                     └─ JCR planning file.xlsx          → planning view
                     ▼
             in-memory dataframes + SQLite TNA file
                     ▼
             Streamlit UI (one process per browser tab)
```

- Order and design keys are normalised (prefixes and punctuation removed) so
  rows from different workbooks join.
- TNA state lives in `%LOCALAPPDATA%\AtlasPPCAI\tna_workspace.sqlite3`, or the
  path in `ATLAS_TNA_DB_PATH`. Two planners on two PCs have two separate states.
- The assistant reads `readme/` with a lexical index; the model key is
  `OPENROUTER_API_KEY` in `.env`.

### 3.4 Default limitations

- Everything runs in one Python process; each click re-executes page code.
- Only reachable on the LAN (or via a tunnel), only while the PC is on.
- No shared TNA state, no audit of who changed what.
- Excel is parsed repeatedly; a large workbook slows every rerun.
- No login, no role separation, no deployment pipeline.

---

## 4. Current structure

### 4.1 Runtime topology

```
 Browser
   │  React SPA (Cloudflare Worker static assets)
   │  Authorization: Bearer <Supabase access token>
   ▼
 FastAPI on Cloudflare (Python Worker, or Docker fallback)
   │  PostgREST over HTTPS, service-role key (server side only)
   ▼
 Supabase Postgres
   ├─ upload_batches
   ├─ fact_master
   ├─ fact_process
   ├─ tna_commitments
   ├─ tna_tasks
   └─ tna_history
```

The browser never receives the Supabase service-role key. It only knows the
project URL and the public anon key, used for password login.

### 4.2 Repository layout (current)

```
Ai agent/
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.ts          # fetch wrapper, bearer token, ApiError
│   │   │   └── hooks.ts           # TanStack Query hooks + invalidation
│   │   ├── auth/AuthContext.tsx   # session state, actor name, sign in/out
│   │   ├── components/
│   │   │   ├── Assistant.tsx      # "Ask ATLAS" slide-over chat
│   │   │   ├── Layout.tsx         # dark sidebar, header, mobile nav
│   │   │   ├── OrderDrawer.tsx    # right-side order detail panel
│   │   │   └── ui.tsx             # Panel, KpiCard, Progress, Pill, Loading…
│   │   ├── lib/
│   │   │   ├── format.ts          # quantity/date/percent + stage labels
│   │   │   ├── source.ts          # filename → source (mirror of backend)
│   │   │   ├── supabase.ts        # client created only when env is present
│   │   │   └── types.ts           # API response types
│   │   ├── pages/
│   │   │   ├── Overview.tsx       # 8 KPIs, flags, delivery load, stages, buyers
│   │   │   ├── Orders.tsx         # search + buyer/process filters + paging
│   │   │   ├── Tna.tsx            # four-field create, one-click complete
│   │   │   ├── Uploads.tsx        # drop zone, detected source, recent batches
│   │   │   ├── StageDashboard.tsx # one stage source, KPI strip + row table
│   │   │   ├── CutToPack.tsx      # stage mix + cut-to-pack order table
│   │   │   └── Login.tsx          # Supabase email/password
│   │   ├── App.tsx                # auth gate + routes
│   │   ├── main.tsx               # providers + router
│   │   └── index.css              # design system, no animations
│   ├── index.html
│   ├── package.json
│   ├── tailwind.config.js
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── wrangler.jsonc             # static-assets Worker, SPA fallback
│   └── .env.example
├── backend/
│   ├── src/
│   │   ├── app.py                 # FastAPI factory, CORS, error handler
│   │   ├── settings.py            # env flags (AUTH_REQUIRED, CORS, cache)
│   │   ├── auth.py                # bearer-token / API-key write guard
│   │   ├── supabase.py            # minimal PostgREST client on httpx
│   │   ├── schemas.py             # Pydantic request models
│   │   ├── worker.py              # Cloudflare Workers ASGI entrypoint
│   │   ├── routers/
│   │   │   ├── health.py          # /api/health + DB check
│   │   │   ├── meta.py            # /api/meta/filters
│   │   │   ├── analytics.py       # dashboard, overview, stages, trend, buyers
│   │   │   ├── orders.py          # list + detail
│   │   │   ├── tna.py             # tasks, completion, commitments, history
│   │   │   ├── uploads.py         # workbook ingest + batch list
│   │   │   └── assistant.py       # /assistant/status + streaming chat
│   │   └── services/
│   │       ├── analytics.py       # aggregation, single-flight TTL cache
│   │       ├── assistant.py       # snapshot builder + OpenRouter stream
│   │       ├── ingest.py          # openpyxl reader, aliases, multi-sheet
│   │       ├── normalise.py       # key / number / date / process rules
│   │       └── tna.py             # task, commitment, history writes
│   ├── scripts/ingest_excel.py    # bulk local Excel → Supabase loader
│   ├── sql/schema.sql             # tables, indexes, views, RLS
│   ├── requirements.txt
│   ├── pyproject.toml
│   ├── wrangler.toml              # Python Worker config
│   ├── Dockerfile                 # container fallback
│   └── .env.example
├── app/                           # legacy Streamlit app (reference)
├── modules/                       # legacy shared modules
├── launchers/                     # legacy .bat start scripts
├── notebooks/                     # learning notebooks + vectorstore
├── data/                          # source workbooks (ignored by Git)
├── readme/                        # assistant document drop-zone
├── samples/                       # template + policy PDF
├── assets/                        # logo
├── archive/                       # superseded versions
├── .env                           # local keys (ignored by Git)
├── .gitignore
├── .gitattributes
├── README.md                      # setup + hosting guide
├── ARCHITECTURE.md                # original split design document
└── REPORT.md                      # this document
```

### 4.3 Frontend routes

| Route | Screen | Notes |
| --- | --- | --- |
| `/` | Overview | Load, flags, needs-attention list, trend, stage completion, buyers, cut-to-pack — one `GET /api/analytics/dashboard` |
| `/orders` | Orders | Search, buyer/process filters, pagination, 30 per page |
| `/orders/:orderKey` | Orders + drawer | Detail opens as a fixed right panel |
| `/stages/:source` | Stage dashboard | `yarn`, `yd`, `yd-wvg`, `greige`, `fdfp` |
| `/cut-to-pack` | Cut-to-pack | Stage mix and first 50 matching orders |
| `/tna` | TNA | Create task, filter, complete |
| `/uploads` | Data in | Drag/click upload, recent batches |
| `*` | Not found | Inline message |

Only four destinations appear in navigation: **Overview, Orders, TNA, Data in**.
Stage and cut-to-pack pages are reached from the overview panels, and order
detail never leaves the Orders screen.

### 4.4 Backend API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Service status and DB connectivity |
| GET | `/api/meta/filters` | Buyers, processes, sources, date range, uploads |
| GET | `/api/analytics/dashboard` | Overview screen in one response: overview, stages, 8-week trend, buyers, watchlist |
| GET | `/api/analytics/overview` | Order/buyer/design counts, quantities, TNA flags |
| GET | `/api/analytics/stages` | Stage totals + cut-to-pack block |
| GET | `/api/analytics/stage-rows?source=` | Raw rows for a stage table |
| GET | `/api/analytics/delivery-trend?weeks=` | PO quantity by ISO week |
| GET | `/api/analytics/buyers?limit=` | PO quantity by buyer |
| GET | `/api/analytics/cut-to-pack` | Cut-to-pack summary only |
| GET | `/api/orders` | Paginated order list (`buyer`, `process`, `q`, `from`, `to`) |
| GET | `/api/orders/{order_key}` | Order header, SKUs, stages, tasks, commitments, history |
| GET | `/api/tna/summary` | Counts for the TNA KPI strip |
| GET | `/api/tna/tasks` | Tasks with overdue decoration |
| POST | `/api/tna/tasks` | Create task (write guard) |
| POST | `/api/tna/tasks/{id}/complete` | Complete task (write guard) |
| GET | `/api/tna/commitments` | Revised commitments |
| POST | `/api/tna/commitments` | Upsert commitment (write guard) |
| GET | `/api/tna/history` | Audit trail |
| GET | `/api/uploads` | Last 50 upload batches |
| POST | `/api/uploads/excel` | Ingest one workbook (write guard) |
| GET | `/api/assistant/status` | Whether the chat is configured, and the model name |
| POST | `/api/assistant/chat` | Stream a plain-text answer from the production snapshot |

### 4.5 Database model

| Table | Purpose | Key columns |
| --- | --- | --- |
| `upload_batches` | Audit of every ingest | `id`, `file_name`, `source`, `status`, `row_counts` |
| `fact_master` | One row per order/design/size/colour SKU | `order_key`, `design_key`, `buyer`, `po_qty`, `shipped_qty`, `ex_factory`, `processes` |
| `fact_process` | Stage rows from each status file | `source`, `order_key`, `order_qty`, `delivered_qty`, `balance_qty`, `commitment_date` |
| `tna_commitments` | Revised commitments | `entity_key`, `revised_commitment`, `updated_by_process` |
| `tna_tasks` | Actions between processes | `task_id`, `assigned_process`, `due_at`, `status` |
| `tna_history` | Immutable audit log | `event_id`, `event_type`, `actor_process`, `old_value`, `new_value` |

Reporting views: `v_order_progress`, `v_stage_summary`, `v_tna_open_tasks`.

RLS is enabled on every table. The service role bypasses it; the anon and
authenticated roles get read-only policies. The FastAPI backend is the only
writer.

### 4.6 Authentication and write protection

- Login is **optional**: if `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`
  are blank, the frontend skips the login screen.
- When Supabase is configured, the backend resolves the bearer token by calling
  Supabase `/auth/v1/user` and records the user's email as the actor.
- `AUTH_REQUIRED` defaults to true when Supabase is configured. Writes return
  `401 Sign in to change production data.` without a valid token.
- `API_KEY` / `X-API-Key` remains accepted for scripts and automation.
- Set `AUTH_REQUIRED=false` for a local backend without the login gate.
- TNA routes ignore a browser-supplied `created_by_process` /
  `completed_by_process` when a real user is signed in, so attribution cannot
  be spoofed from the client.

### 4.7 Ingest rules

- Header names are normalised, then mapped through aliases (`Order No`,
  `ORDER NO`, `PO NO` → `order_no`).
- The master workbook uses row 2 as its header and the sheet is detected by the
  presence of `ORDER NO`, `PO QTY`, `EX FACTORY`, `PROCESS`.
- Stage defaults: Yarn (sheet `Yarn`, header row 1), YD (`YD`, row 2),
  YD-Wvg (`YD-Wvg `, row 2), Greige (`CURRENT ORDERS`, row 5), FDFP (`FDFP`,
  row 1).
- Sheet names are matched ignoring case and stray spaces, so `YD-Wvg` and
  `YD-Wvg ` both resolve.
- Uploading the **YD fabrics status** workbook now expands to all three of its
  sheets (YARN, YD, YD_WVG) in one action. Previously the browser upload stored
  only the YD sheet and silently lost yarn and weaving progress.
- Each source replaces its own rows, so a re-upload is idempotent.
- Unknown extra columns are stored in `payload jsonb`; numeric and date fields
  are parsed defensively.

### 4.8 KPI definitions

| KPI | Definition |
| --- | --- |
| Orders | Distinct `order_key` in `fact_master` |
| Buyers / Designs | Distinct non-empty buyer / design key |
| PO qty | `sum(po_qty)` from `fact_master` |
| Shipped | `sum(shipped_qty)` from `fact_master` |
| Balance | `max(po_qty − shipped_qty, 0)` |
| Completion % | `shipped / po_qty × 100`, capped at 100 |
| Due in 7 days | Orders with `ex_factory` in the next 7 days and balance > 0 |
| Overdue orders | Orders with `ex_factory` in the past and balance > 0 |
| Stage completion | `delivered_qty / order_qty` within one `fact_process` source |
| Overdue TNA | Pending task whose `due_at` is before today |

Order-level completion deliberately uses the master `shipped_qty`, not the sum
of stage `delivered_qty`. Stage rows repeat the order quantity once per process,
so summing them across stages double-counts the PO (this was fixed — see §10).

### 4.9 Latency and structural optimisation

Changes made in this pass, in order of effect:

| # | Change | Effect |
| --- | --- | --- |
| 1 | One pooled `httpx.Client` instead of a new client per Supabase call | TLS handshakes and connections are reused; the Supabase side of each request drops to a keep-alive round trip |
| 2 | `Accept-Encoding: gzip` on the PostgREST client | Analytics JSON compresses several-fold in transit |
| 3 | Explicit column lists; `payload jsonb` never selected for dashboards | Far fewer bytes per page; ingest keeps the payload in the table |
| 4 | Single-flight TTL cache (`threading.RLock`) around facts, order groups, stage summary, filters, last upload and the dashboard | Four panel requests arriving together trigger one database load, not four |
| 5 | `GET /api/analytics/dashboard` | Overview went from 4 API calls to 1 |
| 6 | Access token cached until 30 s before expiry | No `getSession()` call per request, no repeated auth work for parallel calls |
| 7 | `keepPreviousData` on the order list | Filter and page changes keep the table visible while the next page loads |
| 8 | Overview "Needs attention" table (one payload, already cached) | Replaces scanning the whole order list to find late/short orders |

The cache is still invalidated on every write (`clear_cache()`), so a TNA
action or upload is visible on the next refresh; the ceiling is
`CACHE_TTL_SECONDS` (default 60) for read-only refreshes.

### 4.10 In-app assistant ("Ask ATLAS")

- `POST /api/assistant/chat` takes the last 8 chat turns and returns plain text
  streamed from OpenRouter (`text/plain`), so the answer appears token by token
  instead of after a full model round trip.
- The model never receives the database. `services/assistant.py` sends one
  compact snapshot: overview KPIs, stage totals, the 8-week trend, top buyers,
  the 8 most urgent orders, the 15 nearest open TNA tasks, and — only when an
  order number appears in the question — the detail of at most two orders
  (8 SKUs, 12 stage rows, 5 history events).
- Snapshot data is labelled untrusted in the system prompt, and the prompt
  forbids invented numbers, tables and code. Answers are capped by
  `ASSISTANT_MAX_TOKENS` (default 700).
- The chat is read-only: it has no write tool, so it cannot raise or complete
  TNA tasks or touch uploads.
- Config: `OPENROUTER_API_KEY` (same account as the legacy app; a repo-root
  `.env` is read as a fallback), `OPENROUTER_MODEL` (default
  `nvidia/nemotron-3.5-lightning:free`), `ASSISTANT_MAX_TOKENS`, and
  `ASSISTANT_ENABLED` to force it off. With no key the status endpoint reports
  `enabled: false` and the button is hidden.

---

## 5. Workflows

### 5.1 Sign in

1. Supabase admin creates a user under Authentication → Users (no public
   sign-up).
2. The user signs in at the console.
3. Every write carries the Supabase access token; the backend records the
   email as the actor.

### 5.2 Upload a workbook

1. Open **Data in**.
2. Drop an `.xlsx` / `.xlsm` file (or click to choose).
3. The file name is matched to a source in the browser and shown as a badge.
4. Press **Ingest workbook**. One request replaces that source and refreshes
   all cached dashboards.
5. Recent batches list file, source, row count, status and time.

### 5.3 Raise and complete a TNA task

1. Open **TNA**.
2. Type or pick an order number; leaving the field looks up the order and shows
   buyer and first design.
3. Choose the assignee process, type the action (or pick a quick chip), choose
   a due date.
4. Press **Raise** — buyer/design are filled from the order when available.
5. Complete a pending task with one click; the signed-in email and timestamp
   are stored in `tna_tasks` and `tna_history`.

### 5.4 Inspect an order

1. Open **Orders**, search or filter, then click a row.
2. The order panel shows PO/shipped/balance/SKU counts, process tags, order
   plan, stage progress, TNA tasks, commitments and history.
3. Close with the button or `Esc`.

### 5.5 Stage and cut-to-pack review

- Overview lists every stage with a completion bar; clicking one opens
  `/stages/<slug>` with KPIs and the latest 200 rows.
- The cut-to-pack panel links to `/cut-to-pack` for the process mix and the
  first 50 matching orders.

### 5.6 Ask the assistant

1. The **Ask ATLAS** button appears bottom-right when the backend has an
   OpenRouter key.
2. Pick a quick prompt or type a question (an order number, buyer, stage or TNA
   due date works best). Enter sends; the answer streams in.
3. Stop cancels the request; Close keeps the conversation until reload.
4. The assistant is read-only — raise or complete work on the TNA screen.

---

## 6. Configuration

### Backend (`backend/.env` or Cloudflare secrets)

| Variable | Required | Meaning |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | `https://<project>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Server-side key; never sent to the browser |
| `AUTH_REQUIRED` | No | Defaults to true when Supabase is configured |
| `API_KEY` | No | Automation key accepted for writes |
| `CORS_ORIGINS` | Yes in production | Comma-separated browser origins |
| `CACHE_TTL_SECONDS` | No | Analytics cache, default 60 |
| `MAX_PAGE_SIZE` | No | Page-size ceiling, default 200 |
| `OPENROUTER_API_KEY` | No | Enables "Ask ATLAS"; a repo-root `.env` is read as a fallback |
| `OPENROUTER_MODEL` | No | Chat model, default `nvidia/nemotron-3.5-lightning:free` |
| `ASSISTANT_MAX_TOKENS` | No | Answer length cap, default 700 |
| `ASSISTANT_ENABLED` | No | Force the chat on/off regardless of key presence |

### Frontend (`frontend/.env`, build time)

| Variable | Required | Meaning |
| --- | --- | --- |
| `VITE_API_URL` | Yes | Backend base URL, no trailing slash |
| `VITE_SUPABASE_URL` | No | Enables login when set with the anon key |
| `VITE_SUPABASE_ANON_KEY` | No | Browser-safe Supabase key |
| `VITE_API_KEY` | No | Only for scripted writes |

---

## 7. Run locally

### 7.1 Backend

```bash
cd backend
py -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env
# edit .env: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY
# AUTH_REQUIRED=false for a local run without the login gate
.venv/Scripts/python.exe -m uvicorn src.app:app --reload --port 8000
```

Bulk-load the workbooks once (or after a full refresh):

```bash
.venv/Scripts/python.exe scripts/ingest_excel.py ../data
```

### 7.2 Frontend

```bash
cd frontend
npm install
cp .env.example .env
# VITE_API_URL=http://127.0.0.1:8000
# add VITE_SUPABASE_URL + VITE_SUPABASE_ANON_KEY to show the login screen
npm run dev
```

Build and preview:

```bash
npm run build
npm run preview
```

### 7.3 Legacy app (still available)

```bash
py -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
launchers/atlas_ppc_ai.bat
```

Put the workbooks in `data/` first.

---

## 8. Database setup

1. Create a Supabase project (free tier is enough for the dataset size).
2. SQL Editor → run `backend/sql/schema.sql`.
3. Authentication → Users → add each team member with email and password;
   leave public sign-up disabled.
4. Project Settings → API: copy the project URL, the `anon` key and the
   `service_role` key.

---

## 9. Deploy

### 9.1 Backend Worker

```bash
cd backend
npx wrangler login
npx wrangler secret put SUPABASE_URL
npx wrangler secret put SUPABASE_SERVICE_ROLE_KEY
npx wrangler secret put AUTH_REQUIRED        # enter: true
npx wrangler secret put API_KEY              # optional automation key
npx wrangler deploy
```

Verify `https://atlas-ppc-ai-api.<subdomain>.workers.dev/api/health`:

- `database: "connected"` — Worker can reach Supabase.
- `database: "error: …"` — outbound HTTP is blocked; deploy
  `backend/Dockerfile` as a Cloudflare Container or another container host
  instead. Routes, secrets and code stay the same.

### 9.2 Frontend Worker

```bash
cd frontend
cp .env.example .env
# VITE_API_URL=https://atlas-ppc-ai-api.<subdomain>.workers.dev
# VITE_SUPABASE_URL + VITE_SUPABASE_ANON_KEY
npm run build
npx wrangler deploy
```

Then add the frontend URL to the backend `CORS_ORIGINS` and redeploy the API.

### 9.3 Git-based Cloudflare deploys

Create two Workers in the Cloudflare dashboard:

| Worker | Root | Build | Deploy |
| --- | --- | --- | --- |
| `atlas-ppc-ai-api` | `backend` | — | `npx wrangler deploy` |
| `atlas-ppc-ai` | `frontend` | `npm ci && npm run build` | `npx wrangler deploy` |

Add the `VITE_*` values as build-time environment variables on the frontend
Worker.

### 9.4 Container fallback

`backend/Dockerfile` builds the same FastAPI app on port 8080. Use it when the
Python Worker cannot make outbound requests (uploads and auth verification
both need outbound HTTP).

---

## 10. Defects fixed in this pass

| # | Area | Defect | Fix |
| --- | --- | --- | --- |
| 1 | Analytics | Order-level delivered/balance summed every stage row, so one 1,000-PO order could show 1,600 delivered and 100% completion | Order-level delivered now uses master `shipped_qty`; `overview`, `list_orders` and `order_detail` agree |
| 2 | Analytics | Overview completion % used stage sums while the KPI used shipped qty, giving contradictory numbers | Completion is `shipped / po_qty` everywhere |
| 3 | Upload | The YD fabrics workbook contains Yarn, YD and YD-Wvg sheets, but one upload stored only YD and silently dropped the other two stages | `ingest_workbook` detects that workbook and ingests all three sheets, returning per-source counts |
| 4 | Upload | Sheet matching was case/space sensitive; `YD-Wvg` with or without the trailing space could fall back to the first sheet | `_match_sheet` matches names ignoring case and stray spaces |
| 5 | Upload | A missing source could reach string operations before validation | Source detection is whitespace-safe and validates before parsing |
| 6 | API | Supabase connection failures raised an unhandled `httpx.ConnectError` (500 traceback) on read routes | Transport errors are wrapped in `SupabaseError` and return a clean 503 |
| 7 | Auth | A failed `getSession()` left the app on the boot screen forever | Session errors clear the session and always end loading |
| 8 | TNA | A stale order lookup could attach the previous order's buyer/design after the user typed a new order number | Lookup context is keyed to the order number and ignored when it differs |
| 9 | TNA | Complete-task response omitted the actor and notes | Response returns `completed_by_process` and `completion_notes` |
| 10 | UI | Stage dashboard order links were unencoded and produced `/orders/` for blank order numbers | Links are encoded, and blank numbers render as a dash |
| 11 | UI | "Unknown stage" hint pointed to stage links that no longer exist in the sidebar | Hint now points to the overview's stage panel |
| 12 | UI | "Delivered" labels showed shipped quantity after the metric fix | Relabelled to "Shipped" on Overview, Orders and the order panel |
| 13 | Repo | `.gitignore` missed OS files, SQLite databases, coverage/egg artefacts and CSV exports | Expanded rules; vectorstore pickle explicitly kept |
| 14 | Repo | Mixed Windows/Unix line endings risked noisy diffs and broken `.bat` files on clone | Added `.gitattributes` with LF for source and CRLF for batch files |
| 15 | TNA | A `due_at` value returned without a timezone offset crashed overdue decoration (`can't subtract offset-naive and offset-aware datetimes`), taking down the task list and chat snapshot | Naive timestamps are treated as UTC |

---

## 11. Verification

Performed:

- `npm run build` in `frontend/` — TypeScript project build and Vite production
  build pass (735 modules; 886 kB JS / 248 kB gzip).
- `python -m compileall -q src scripts` in `backend/` — passes.
- Analytics smoke test with stubbed Supabase rows — overview, stages, trend,
  buyers, filters, order list, order detail, TNA summary and decoration run
  without errors; completion and delivered quantities now agree.
- `/api/analytics/dashboard` returns 200 with all five blocks, and a second call
  is served from the cache (identical object, no new Supabase round trips).
- Assistant context — an order number in the question resolves to exactly that
  order; open TNA tasks and the watchlist are included; `/api/assistant/status`
  reports `enabled: true` with the configured model.
- Assistant streaming — a mock SSE endpoint produced three chunks in order,
  confirming the OpenRouter parser and delta handling.
- Ingest smoke test — master header mapping, date/week parsing and filename
  detection for all five workbook types.
- Multi-sheet ingest — a workbook with `Yarn`, `YD`, `YD-Wvg` sheets loads three
  sources in one call.
- `POST /api/tna/tasks` without a token, with `AUTH_REQUIRED=true` — returns
  `401 {"detail": "Sign in to change production data."}`.
- `/api/health` with Supabase unreachable — returns 200 with
  `database: "error: …"`; `/api/orders` now returns 503 with a readable message
  instead of a traceback.

Not verified (needs external accounts or a browser):

- Live Supabase login, schema creation, ingest and attributed writes.
- A live OpenRouter answer with the real key and model (parsing is tested
  against a mock only).
- Cloudflare Python Worker outbound HTTP (uploads and auth) and streaming.
- Visual layout of the new attention table and chat panel; no screenshot was
  taken.
- End-to-end upload of the real factory workbooks.
- No before/after latency measurement against real Supabase data; the gains
  above are structural (fewer round trips, fewer bytes, pooled connections),
  not a benchmark.

---

## 12. GitHub readiness

The folder is now a clean Git candidate:

- `.env` and every `.env.*` (except `.env.example`) are ignored.
- `data/` workbooks, `node_modules/`, `dist/`, `.venv/`, `.wrangler/`,
  `__pycache__/`, SQLite files and build caches are ignored.
- `.gitattributes` normalises line endings and marks binary assets.
- No service-role key, anon key or OpenRouter key is stored in tracked files.

First push:

```bash
cd "Ai agent"
git init -b main
git add .
git commit -m "ATLAS PPC AI: React/FastAPI console, Supabase data layer, docs"
git remote add origin https://github.com/<account>/<repo>.git
git push -u origin main
```

Before pushing, confirm `git status` does not list `.env`, a workbook or a key.

---

## 13. Known limitations and next steps

1. **Cloudflare Python Worker outbound HTTP is unproven.** Test `/api/health`,
   one upload and one assistant answer after deploy; fall back to the container
   if any fail.
2. **The assistant is read-only and snapshot-bound.** It answers from the
   compact snapshot and at most two order details per question; questions that
   need raw payload columns, `readme/` policy documents or more than two orders
   need a follow-up. The legacy document index is not ported.
3. **No automated test suite.** The smoke checks in §11 are scripts, not tests.
4. **No latency benchmark.** The optimisations are structural; measure with
   `curl -w '%{time_total}'` against the deployed API before quoting numbers.
5. **Cache staleness.** Reads can be up to `CACHE_TTL_SECONDS` old (default
   60); writes clear it immediately.
6. **Assistant cost and abuse.** Every question is a paid LLM call and the
   endpoint is unauthenticated (like the read routes). Add a per-user rate
   limit and, if needed, a smaller/free model before wide rollout.
7. **Bundle size.** The 886 kB bundle is mostly Recharts. Use route-level
   `React.lazy` if load time matters on slow factory networks.
8. **Legacy artifacts remain.** `app/`, `modules/`, `archive/` and `notebooks/`
   are intentionally retained. Remove them only after the web app is signed off.
9. **Single-tenant auth.** Any Supabase user can write. Add roles (planner,
   process owner, admin) if read/write separation is required.
10. **Legacy dashboard depth.** The YD / YD-Wvg drill-downs in the Streamlit app
    are richer than the current stage page; port any missing columns into
    `fact_process` and the stage table if planners rely on them.

---

## 14. Quick reference

| Task | Command / location |
| --- | --- |
| Start API | `cd backend && python -m uvicorn src.app:app --reload --port 8000` |
| Start console | `cd frontend && npm run dev` |
| Build console | `cd frontend && npm run build` |
| Bulk ingest | `cd backend && python scripts/ingest_excel.py ../data` |
| Deploy API | `cd backend && npx wrangler deploy` |
| Deploy console | `cd frontend && npx wrangler deploy` |
| Health check | `GET /api/health` |
| Assistant status | `GET /api/assistant/status` |
| API docs | `GET /docs` |
| Database DDL | `backend/sql/schema.sql` |
| Legacy app | `launchers/atlas_ppc_ai.bat` |
| Legacy TNA store | `%LOCALAPPDATA%\AtlasPPCAI\tna_workspace.sqlite3` |

---

*End of report.*
