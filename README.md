# ATLAS PPC AI — workspace

Production-control ("PPC") analytics workspace for a garment/knit factory.
A single Streamlit application turns the factory's daily Excel status files into
order-level dashboards, TNA (Time & Action) workspaces and an AI assistant that
can read documents from a "Read Me" folder.

The workspace is being split into a deployable web product: `frontend/` (React)
and `backend/` (FastAPI + Supabase), both hosted on Cloudflare. The original
Streamlit app stays in `app/` as the reference implementation. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the full design and deployment steps.

---

## 1. What is here

| Area | What it does |
| --- | --- |
| `app/atlas_ppc_ai.py` | Legacy app. ~13,000-line Streamlit app: order report, six dashboards, TNA workspace, AI chat. |
| `frontend/` | React 18 + TypeScript + Vite + Tailwind + Recharts SPA for the deployed product. |
| `backend/` | FastAPI service over Supabase (Postgres), Excel ingest and TNA API. |
| `app/experiments/` | Two earlier, standalone prototypes (Pinecone CSV agent, web market-research agent). |
| `modules/` | Shared libraries the app imports. |
| `notebooks/` | Learning notebooks (RAG, LangGraph, agents) and the exported cell code. |
| `data/` | Source Excel workbooks the app reads (not committed). |
| `readme/` | Document drop-zone indexed by the assistant. |
| `samples/` | Reference template + policy document. |
| `assets/` | Logo and static media. |
| `archive/` | Superseded versions, an old launcher and a zip of course exercises. |

---

## 2. Folder structure

```
Ai agent/
├── frontend/                      # React SPA (Cloudflare Workers static assets)
│   ├── src/
│   │   ├── api/                   # typed client + react-query hooks
│   │   ├── components/            # layout and UI primitives
│   │   ├── lib/                   # types, formatting
│   │   ├── pages/                 # overview, orders, stages, TNA, uploads
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── wrangler.jsonc
│   ├── package.json
│   └── .env.example
├── backend/                       # FastAPI (Cloudflare Python Worker)
│   ├── src/
│   │   ├── app.py                 # FastAPI factory + CORS
│   │   ├── supabase.py            # PostgREST client
│   │   ├── routers/               # health, meta, analytics, orders, tna, uploads
│   │   ├── services/              # analytics, Excel ingest, TNA, normalisation
│   │   └── worker.py              # Workers ASGI entrypoint
│   ├── scripts/ingest_excel.py    # local Excel → Supabase loader
│   ├── sql/schema.sql             # Supabase tables, views, RLS
│   ├── wrangler.toml
│   └── Dockerfile                 # fallback container target
├── app/
│   ├── atlas_ppc_ai.py            # legacy Streamlit application
│   └── experiments/
│       ├── csv_agent_app.py       # Pinecone + MiniLM CSV Q&A prototype
│       └── market_research_agent.py  # Gradio + Cohere web research prototype
├── modules/
│   ├── readme_knowledge.py        # index / search the readme/ folder
│   ├── readme_report.py           # fill Excel templates with PPC stage columns
│   └── tna_workspace_store.py     # SQLite store for TNA tasks & commitments
├── launchers/
│   ├── atlas_ppc_ai.bat           # run the app locally
│   └── atlas_ppc_ai_team.bat      # serve on the LAN (0.0.0.0:8501) for team trials
├── notebooks/
│   ├── 2nd agent.ipynb
│   ├── 30 Aug - LangGraph.ipynb
│   ├── 5 Sep - Agentic RAG.ipynb
│   ├── First Ai.ipynb
│   ├── Lama_index 5th sep class work.ipynb
│   ├── my first project.ipynb
│   ├── Notebook_Code.txt          # exported cells of the working notebook
│   └── vectorstore/               # policy_faiss (index.faiss + index.pkl)
├── data/                          # source workbooks (see data/README.md)
├── readme/                        # assistant document drop-zone
├── samples/
│   ├── YD DASHBOARD TEMPLATE.xlsx # template filled by readme_report.py
│   └── Ecommerce_Customer_Care_Policy.pdf
├── assets/atlas_logo.jpg
├── archive/                       # superseded code, kept for reference
├── requirements.txt
├── .env                           # API keys (never commit)
└── .gitignore
```

Path conventions: the app resolves `data/`, `readme/` and `assets/` from the
project root, and adds `modules/` to `sys.path` at startup, so it runs from any
working directory.

---

## 3. The main application

**Startup:** `launchers/atlas_ppc_ai.bat` → `.venv\Scripts\python.exe -m streamlit run app\atlas_ppc_ai.py`.

### Data pipeline

1. `load_master_file()` opens `data/OVER ALL MEETING FILE.xlsx`, auto-detects the
   sheet with the required columns (`ORDER NO`, `PO QTY`, `EX FACTORY`, `PROCESS`)
   and normalises headers.
2. Loaders for `YD fabrics status.xlsx` (Yarn / YD / YD-Wvg), `JCR planning file.xlsx`,
   `GREIGE FABRIC STATUS.xlsx` and `FDFP STATUS.xlsx` feed the source dashboards.
3. Matching keys normalise order numbers (prefixes such as `39-` ignored) and design
   numbers so rows from different workbooks line up.
4. Process classification tags each order with the stages it has reached
   (warehouse, cutting, sewing, filling, checking, packing, fabric washing).

### Screens

- **REPORT / Live Order Status** — filter by buyer, order, process, delivery week;
  order header, process summary, design-wise progress, ex-factory dates.
- **DASHBOARD → YARN, YD, YD WVG** — yarn and fabric (greige, dyed, woven) progress.
- **DASHBOARD → CUT TO PACK** — stage buckets per period with drill-down tables and
  colour-coded charts per stage.
- **DASHBOARD → OVER ALL** — process dashboard across all orders.
- **DASHBOARD → TNA** — order / design TNA summary.
- **TNA WORKSPACE** — ten process indices (YARN, YD IN, YD OSD, YD WVG IN, YDWVG OSW,
  GREIGE, FDFP APM, FDFP OUTSIDE, OTHER PROCESS, CUT TO PACK BY LOCATION WISE) with
  pending/overdue views, task creation and completion, revised-commitment upload per
  acting process, and history. Backed by SQLite (`tna_workspace_store.py`), stored in
  `%LOCALAPPDATA%\AtlasPPCAI\tna_workspace.sqlite3` unless `ATLAS_TNA_DB_PATH` is set.
- **AI assistant** — `agno` + OpenRouter model, answers from the `readme/` index
  (`readme_knowledge.py`) and can generate a filled Excel report
  (`readme_report.py`, which appends `PPC Order/Fabric/Cutting/Sewing/Checking/Packing
  Qty`, packing balance, status, ex-factory, match level and notes sheet).

### Configuration (`.env`)

```
OPENROUTER_API_KEY   # chat model access
ATLAS_TNA_DB_PATH    # optional SQLite location
ATLAS_TNA_REPO_PATH  # optional shared TNA repository
```

`.env` also contains keys used by the prototypes/notebooks
(`PINECONE_API_KEY`, `COHERE_API_KEY`, `GOOGLE_API_KEY`).

---

## 4. Prototypes and notebooks

- `app/experiments/csv_agent_app.py` — upload/describe a CSV, embed rows with
  `all-MiniLM-L6-v2`, upsert to Pinecone and query the agent. Needs `pinecone`
  and `sentence-transformers` (not in `requirements.txt`).
- `app/experiments/market_research_agent.py` — DuckDuckGo scrape + Cohere grounded
  answer in a Gradio UI. Needs `gradio`, `cohere`, `requests`, `beautifulsoup4`.
- `notebooks/` — progressive learning work: first RAG/FAISS app (with the
  exported `vectorstore/` index), LangGraph state graphs, reflection/tool agents
  and an agentic-RAG experiment; `Notebook_Code.txt` is the plain-text export of
  the working data-loading cells that became the main app.
  Run notebooks with the `notebooks/` folder as the working directory so the
  relative `vectorstore/` and `../data` paths resolve.

---

## 5. Archive

| File | Status |
| --- | --- |
| `ATLAS PPCAI.py` | Superseded by `app/atlas_ppc_ai.py`; byte-identical to `ATLAS PPCAI back up 4.11.26.py` |
| `ATLAS PPCAI back up 4.11.26.py` | Duplicate of the above |
| `ATLAS PPCAI-backup.py` | Earlier 8.4k-line build |
| `ATLAS PPCAI_back up.py` | Earliest 2.1k-line build (no TNA/readme modules) |
| `Run Atlas PPC AI.bat` | Replaced by `launchers/atlas_ppc_ai.bat` |
| `6 Sep-…zip` | Course exercises (llama_index demo, pinecone/agno agent) |

---

## 6. Web app: run and host

The interface is a dense operations console: four destinations (Overview,
Orders, TNA, Data in), order detail in a side panel, one-click workbook ingest,
a four-field TNA form, an "Ask ATLAS" chat that answers from the loaded data,
and no animation anywhere. The overview is one API call (`/api/analytics/dashboard`)
served from a shared, pooled Supabase client and a 60-second cache.

For a single-document overview of the legacy and current architecture, data
model, workflows and deployment, see [REPORT.md](REPORT.md). The YD fabrics
workbook is expanded to its Yarn, YD and YD-Wvg sheets in one upload.

**Stack**

- Frontend: React 18, TypeScript, Vite, Tailwind, Recharts, TanStack Query,
  React Router, `@supabase/supabase-js`.
- Backend: FastAPI, httpx (PostgREST), openpyxl, Pydantic, uvicorn.
- Data: Supabase Postgres (schema in `backend/sql/schema.sql`).
- Hosting: Cloudflare Workers (static assets for the frontend, Python Worker
  for the API; `backend/Dockerfile` is the container fallback).

**Prerequisites:** Node 20+, Python 3.11+, a Supabase project, a Cloudflare
account and `wrangler` (installed with the frontend `npm install`).

### 6.1 Database and login users

1. Supabase → SQL Editor → run `backend/sql/schema.sql`.
2. Supabase → Authentication → Users → add each team member with email and
   password. Leave public sign-up disabled; the app has no self-registration.
3. Supabase → Project Settings → API: copy the project URL, the `anon` key
   (browser) and the `service_role` key (backend only).

### 6.2 Run locally

```bash
# Backend
cd backend
py -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env
# edit .env: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY
# set AUTH_REQUIRED=false for a backend without the login gate
# set OPENROUTER_API_KEY to turn on the in-app assistant
.venv/Scripts/python.exe -m uvicorn src.app:app --reload --port 8000

# Ingest the workbooks (once per refresh)
.venv/Scripts/python.exe scripts/ingest_excel.py ../data

# Frontend, in a second terminal
cd frontend
npm install
cp .env.example .env
# VITE_API_URL=http://127.0.0.1:8000
# VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY enable the login screen
npm run dev
```

If the two `VITE_SUPABASE_*` values are blank, the frontend skips login and the
backend must use `AUTH_REQUIRED=false`. Once they are set, writes are recorded
against the signed-in email.

### 6.3 Host on Cloudflare

```bash
# API Worker
cd backend
npx wrangler login
npx wrangler secret put SUPABASE_URL
npx wrangler secret put SUPABASE_SERVICE_ROLE_KEY
npx wrangler secret put AUTH_REQUIRED          # enter: true
# optional automation key, instead of a user token
npx wrangler secret put API_KEY
# optional: enables the in-app assistant
npx wrangler secret put OPENROUTER_API_KEY
npx wrangler deploy
# check https://atlas-ppc-ai-api.<subdomain>.workers.dev/api/health

# Frontend Worker
cd ../frontend
cp .env.example .env
# VITE_API_URL=https://atlas-ppc-ai-api.<subdomain>.workers.dev
# VITE_SUPABASE_URL=https://<project>.supabase.co
# VITE_SUPABASE_ANON_KEY=<anon key>
npm run build
npx wrangler deploy
```

After the first frontend deploy, add its URL to the backend `CORS_ORIGINS`
(plain variable in `wrangler.toml` or the dashboard) and redeploy the API.

For Git-based deploys in the Cloudflare dashboard, create two Workers: the API
with root `backend` and deploy command `npx wrangler deploy`, and the frontend
with root `frontend`, build `npm ci && npm run build`, deploy
`npx wrangler deploy`. Add the same `VITE_*` values as build-time environment
variables on the frontend Worker.

If the API Worker cannot make outbound requests during workbook ingest, deploy
`backend/Dockerfile` as a Cloudflare Container instead and keep the same
routes and secrets. The upload path is the only route that calls Supabase and
the auth check needs outbound HTTP too, so `/api/health` and one login test are
the verification points.

Architecture and packaging notes: [ARCHITECTURE.md](ARCHITECTURE.md#6-deployment).

---

## 7. Setup

The committed `.venv` is stale — it points at a Python 3.11 install that no
longer exists on this machine. Recreate it:

```bash
py -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

Then double-click `launchers/atlas_ppc_ai.bat` (team access:
`launchers/atlas_ppc_ai_team.bat`). Put the source workbooks in `data/` first.
This runs the legacy Streamlit app. For the deployed frontend/backend, use
section 6 instead.
