# ATLAS PPC AI — frontend / backend split

This document explains how the single-file Streamlit app is split into a
deployable web product: a React frontend, a FastAPI backend, Supabase as the
database, and both sides hosted on Cloudflare.

The original app stays in `app/atlas_ppc_ai.py` as the source of truth for
business logic while each screen is ported. Nothing is deleted.

---

## 1. What we are using

### Today (local)

| Layer | Technology | Notes |
| --- | --- | --- |
| UI | Streamlit 1.x + `streamlit-aggrid` | One 13,000-line file, six dashboards, TNA workspace, chat |
| Data | Excel workbooks in `data/` | `pandas` + `openpyxl`, reloaded from disk |
| TNA state | SQLite (`tna_workspace_store.py`) | Local file per machine, not shared |
| AI | `agno` + OpenRouter, lexical RAG over `readme/` | Keys in `.env` |
| Hosting | `launchers/*.bat` on a Windows PC / LAN | Nobody outside the LAN can open it |

### Target (deployed)

| Layer | Technology | Why |
| --- | --- | --- |
| Frontend | React 18 + TypeScript + Vite | Static build, deploys free to Cloudflare |
| Styling | Tailwind CSS | Fast, consistent, no component-library lock-in |
| Charts | Recharts | React-native SVG charts, small bundle |
| Data fetching | TanStack Query | Caching, retries, loading/error states |
| Routing | React Router | One route per existing screen |
| Backend | FastAPI (Python 3.12+) | Reuses the Python analytics logic; auto OpenAPI docs |
| DB | Supabase Postgres | Shared, hosted, Auth + REST API + row-level security |
| DB access | Supabase REST (PostgREST) over `httpx` | Pure Python — works both in Docker and Cloudflare Python Workers |
| Hosting | Cloudflare Workers Static Assets + Workers (Python) or Containers | Both halves on one platform, one `wrangler` login |
| CI/CD | GitHub → Cloudflare Git integration | Push to `main`, build and deploy |
| Auth | Supabase Auth (email magic link) + optional API key for writes | Needed once more than one team edits TNA |

Why split at all: Streamlit runs the whole Python app on every click and holds
session state in the browser tab. A React frontend calls small JSON endpoints,
so the dashboard is fast on phones/tablets, the database is shared instead of
per-PC SQLite, and deployments no longer depend on one Windows machine being
switched on.

---

## 2. Repository layout

```
Ai agent/
├── app/                      # legacy Streamlit app (reference implementation)
├── modules/                  # legacy shared Python modules
├── frontend/                 # NEW — React SPA
│   ├── src/
│   │   ├── api/              # typed fetch client + query keys
│   │   ├── components/       # layout, KPI cards, charts, tables, filters
│   │   ├── pages/            # Overview, Orders, Order detail, Stage, TNA, Upload
│   │   ├── lib/              # types, formatting helpers
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── wrangler.jsonc        # Cloudflare static-assets Worker
│   └── .env.example
├── backend/                  # NEW — FastAPI service
│   ├── src/
│   │   ├── app.py            # FastAPI application factory + CORS
│   │   ├── settings.py       # env configuration
│   │   ├── supabase.py       # PostgREST client (httpx)
│   │   ├── auth.py           # optional API-key guard for writes
│   │   ├── schemas.py        # request/response models
│   │   ├── routers/          # health, meta, analytics, orders, tna, uploads
│   │   ├── services/         # analytics aggregation, Excel ingest, process tags
│   │   └── worker.py         # Cloudflare Python Worker entrypoint
│   ├── scripts/ingest_excel.py  # local Excel → Supabase loader
│   ├── sql/schema.sql        # Supabase tables, views, RLS
│   ├── requirements.txt
│   ├── pyproject.toml
│   ├── wrangler.toml         # Cloudflare Python Worker config
│   ├── Dockerfile            # fallback: deploy as a container
│   └── .env.example
├── ARCHITECTURE.md           # this file
└── README.md
```

---

## 3. Data flow

```
 Excel workbooks (data/)
        │
        │  backend/scripts/ingest_excel.py  (local, pandas)
        │  or POST /api/uploads/excel       (browser upload)
        ▼
 Supabase Postgres
   ├── upload_batches
   ├── fact_master        (one row per SKU from OVER ALL MEETING FILE)
   ├── fact_process       (YARN / YD / YD_WVG / GREIGE / FDFP rows)
   ├── tna_commitments    (replaces the per-process Excel + SQLite table)
   ├── tna_tasks
   └── tna_history
        │
        │  PostgREST (HTTPS + service-role key, server side only)
        ▼
 FastAPI  /api/analytics/*  /api/orders/*  /api/tna/*  /api/uploads/*
        │
        │  JSON over HTTPS + CORS
        ▼
 React SPA (Cloudflare)  →  browser / phone / tablet
```

Excel stays the input format because that is what the factory produces. It is
normalised once on ingest, not re-read on every page load.

### Ingestion rules

- Headers are normalised (upper-case, collapsed spaces), then mapped through an
  alias list per file (for example `Order No`, `ORDER NO`, `PO NO` all become
  `order_no`).
- The master workbook is read at `header=1` (row 2) and the sheet is picked by
  looking for `ORDER NO`, `PO QTY`, `EX FACTORY`, `PROCESS`.
- `order_key` / `design_key` strip prefixes and punctuation so rows from
  different workbooks join correctly (same rule as `normalize_order_number`).
- Every `PROCESS` string is classified into `YARN`, `YD`, `YD WEAVING`,
  `GREIGE`, `FDFP`, `WASHING / SANFO`, `OTHER PROCESS`, `CUT TO PACK` and stored
  in `fact_master.processes` (`text[]`), which replaces the `_IS_*` flag columns.
- Numeric columns are parsed defensively (commas, blanks, `-`) and stored as
  `numeric`; dates as `date`. Unknown extra columns are kept in `payload jsonb`
  so nothing from the source sheet is lost.

---

## 4. Database schema

Full DDL and RLS policies: `backend/sql/schema.sql`. Summary:

| Table | Purpose | Key columns |
| --- | --- | --- |
| `upload_batches` | Audit trail of every ingest | `id`, `file_name`, `source`, `status`, `row_counts`, `created_at` |
| `fact_master` | Order/SKU level plan | `order_key`, `design_key`, `buyer`, `po_qty`, `ex_factory`, `processes` |
| `fact_process` | Stage-level progress from each status file | `source`, `order_key`, `order_qty`, `delivered_qty`, `balance_qty`, `commitment_date`, `status` |
| `tna_commitments` | Revised commitments (was SQLite + Excel) | `entity_key`, `revised_commitment`, `rev_date`, `updated_by_process` |
| `tna_tasks` | Actions raised between processes | `task_id`, `assigned_process`, `status`, `due_at` |
| `tna_history` | Immutable audit log | `event_id`, `entity_key`, `event_type`, `created_at` |

Views for BI tools (Metabase, Power BI) and quick checks:

- `v_order_progress` — per order: buyer, PO qty, earliest ex-factory, received/delivered/balance.
- `v_stage_summary` — per source: rows, orders, ordered qty, delivered qty, completion %.
- `v_tna_open_tasks` — pending tasks with days-overdue.

### Security

- RLS is enabled on every table.
- The frontend never talks to Supabase directly in this design; it talks to
  FastAPI. Database keys live only in Cloudflare Worker secrets.
- Read endpoints are open by default so shop-floor tablets can load dashboards.
- Write endpoints (uploads, TNA edits) require a Supabase bearer token when
  `AUTH_REQUIRED` is on (the default once Supabase is configured). `X-API-Key`
  is still accepted when `API_KEY` is set, for scripts.
- The frontend has email/password login; users are created by the Supabase
  project admin and the signed-in email is recorded as the actor on writes.

---

## 5. What the analytics need

The old app computed everything in pandas per rerun. The new backend needs the
same measures, defined once and served as JSON.

### Backend endpoints

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | service + DB connectivity |
| GET | `/api/meta/filters` | buyers, processes, sources, date range, last uploads |
| GET | `/api/analytics/overview` | orders, buyers, designs, PO qty, due-in-7-days, open/overdue TNA, completion % |
| GET | `/api/analytics/stages` | per stage: rows, orders, ordered, delivered, balance, completion % |
| GET | `/api/analytics/delivery-trend?weeks=8` | PO qty and order count by ex-factory week |
| GET | `/api/analytics/buyers?limit=10` | PO qty by buyer |
| GET | `/api/analytics/cut-to-pack` | cut-to-pack orders, qty, stage mix |
| GET | `/api/orders` | paginated order list with progress (`buyer`, `process`, `q`, `from`, `to`) |
| GET | `/api/orders/{order_key}` | order header, SKU rows, stage rows, TNA tasks/history |
| GET | `/api/tna/tasks?process=&status=` | task list, overdue flag |
| POST | `/api/tna/tasks` | create task |
| POST | `/api/tna/tasks/{id}/complete` | complete task |
| GET | `/api/tna/history?order_no=` | audit trail |
| POST | `/api/tna/commitments` | upsert revised commitment |
| POST | `/api/uploads/excel` | ingest a workbook (`source`, `sheet`, `header_row`) |
| GET | `/api/uploads` | upload history |

### Definition of each KPI

- **Orders** — distinct `order_key` in `fact_master`.
- **Buyers / Designs** — distinct non-empty `buyer` / `design_key`.
- **PO Qty** — `sum(po_qty)` from `fact_master`.
- **Received / Delivered / Balance** — from `fact_process` numeric columns for
  stage-level reporting.
- **Order delivered / balance** — `shipped_qty` and `po_qty - shipped_qty` from
  `fact_master`. Stage `delivered_qty` is never summed across stages, because
  each stage row repeats the same order quantity.
- **Completion %** — `shipped_qty / nullif(po_qty, 0)`, capped at 100 at order
  level; `delivered / order_qty` within one stage source.
- **Due in 7 days** — orders with `ex_factory` between today and today+7 and
  balance > 0.
- **Delivery trend** — ex-factory week buckets; shows load on the factory.
- **Overdue TNA** — `status = 'Pending'` and `due_at < now()`.

### Screens (one route each)

| Route | Replaces |
| --- | --- |
| `/` | DASHBOARD → OVER ALL / overview |
| `/orders` | REPORT / Live Order Status |
| `/orders/:orderKey` | Order drill-down |
| `/stages/yarn`, `/stages/yd`, `/stages/yd-wvg` | YARN, YD, YD WVG dashboards |
| `/stages/greige`, `/stages/fdfp` | Greige + FDFP source dashboards |
| `/cut-to-pack` | CUT TO PACK dashboard |
| `/tna` | TNA WORKSPACE (index tabs, create/complete, history) |
| `/uploads` | Excel ingest + audit |

The research assistant is delivered as **Ask ATLAS**:
`POST /api/assistant/chat` streams an OpenRouter answer built from a compact
production snapshot (KPIs, stages, trend, buyers, urgent orders, open TNA, plus
at most two orders named in the question). It is read-only and needs only
`OPENROUTER_API_KEY` in the backend environment. Not ported: the legacy
`readme/` document index (`modules/readme_knowledge.py`) and the generated
Excel report (`readme_report.py`).

---

## 6. Deployment

### 6.1 Supabase

1. Create a project at supabase.com (free tier is enough to start).
2. SQL Editor → paste and run `backend/sql/schema.sql`.
3. Project Settings → API: copy
   - Project URL → `SUPABASE_URL`
   - `service_role` key → `SUPABASE_SERVICE_ROLE_KEY` (backend only, never in the frontend)

### 6.2 Load the first data

```bash
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
copy .env.example .env    # then fill SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY
.venv/Scripts/python.exe scripts/ingest_excel.py ../data --reset
```

The script ingests whichever of the five known workbooks exist in the folder and
prints row counts. CSV exports also work.

### 6.3 Backend on Cloudflare

Cloudflare Python Workers reached GA in September 2026 and run FastAPI through
an ASGI connector (`workers.asgi`), so the same app object is used locally and
in production.

```bash
cd backend
npm install -g wrangler          # or: npx wrangler
wrangler login
wrangler secret put SUPABASE_URL
wrangler secret put SUPABASE_SERVICE_ROLE_KEY
wrangler secret put API_KEY      # optional, protects writes
uv run pywrangler deploy         # or: npx wrangler deploy
```

The API is then at `https://atlas-ppc-ai-api.<account>.workers.dev`.

**Verify the database link first.** Python Workers run CPython in WebAssembly,
so a library that opens raw sockets (including some HTTP clients) can behave
differently from a normal server. After deploying, open `/api/health`:

- `"database": "connected"` — the Worker can reach Supabase. Continue.
- `"database": "error: ..."` — the Worker cannot make the outbound request.
  Deploy `backend/Dockerfile` instead, either as a Cloudflare Container
  (Workers Paid plan, same account and domain) or on any Docker host
  (Render, Fly.io, a factory server). No API code changes are needed.

Runtime limits to respect even when it works: no writable disk, 128 MB memory,
CPU time per request. That is why pages read pre-ingested Supabase rows instead
of parsing Excel per request. Large workbooks should go through the local ingest
script rather than the upload endpoint.

### 6.4 Frontend on Cloudflare

```bash
cd frontend
npm install
copy .env.example .env    # VITE_API_URL=http://127.0.0.1:8000 for local dev
npm run dev
```

Production: push the repo to GitHub, then in the Cloudflare dashboard create a
**Workers** project connected to the repo with:

- Root directory: `frontend`
- Build command: `npm ci && npm run build`
- Deploy command: `npx wrangler deploy`
- Environment variable: `VITE_API_URL=https://atlas-ppc-ai-api.<account>.workers.dev`
  (and `VITE_API_KEY` if writes are protected)

`frontend/wrangler.jsonc` already declares `dist/` as static assets with
single-page-application fallback, so deep links like `/orders/123` work.

Set `CORS_ORIGINS` on the backend to the Cloudflare frontend URL.

### 6.5 GitHub

```bash
git init
git add .
git commit -m "Split ATLAS PPC AI into frontend and backend"
git remote add origin <your-repo-url>
git push -u origin main
```

`.gitignore` already excludes `.venv/`, `node_modules/`, `dist/`, `.env`,
`data/*.xlsx` and the SQLite file. Do not commit real workbooks or keys.

---

## 7. Migration order

1. Run the schema, ingest the workbooks, check `/api/analytics/overview`.
2. Point the frontend at the API and confirm the Overview and Orders pages
   against the numbers shown by the Streamlit app (same day, same filters).
3. Port the YD / YD WVG specific drill-downs (the two largest legacy renderers,
   ~1,800 lines each). These need extra columns from their source sheets — add
   them to `fact_process.payload` or as typed columns before building the UI.
4. Move TNA writes to Supabase, then retire `tna_workspace_store.py`'s SQLite
   path.
5. ~~Port the assistant.~~ Done for live data (see §5). The `readme/` policy
   document index and Excel report export are still open.

Keep the Streamlit app running until step 4 is signed off; both can read the
same Excel files in parallel.

---

## 8. Cost / limit notes

- Cloudflare Workers free plan: 100k requests/day, static assets free.
  Python Workers still count as Workers requests.
- Cloudflare Containers require the Workers Paid plan ($5/month base).
- Supabase free tier: 500 MB database, pauses after 7 days idle. Factory data
  (a few thousand rows per week) fits comfortably.
- LLM calls ("Ask ATLAS") are the only variable cost; keep
  `OPENROUTER_API_KEY` in Worker secrets and use `ASSISTANT_MAX_TOKENS` to cap
  answer length.
