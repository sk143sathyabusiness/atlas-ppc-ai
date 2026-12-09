# Architecture

## Topology (verified)
```
Browser → React SPA (frontend/, Cloudflare static assets)
        → FastAPI (backend/src, Cloudflare Python Worker or Docker)
        → Supabase Postgres via PostgREST (httpx, service-role key, server only)
Legacy: launchers/*.bat → Streamlit app/atlas_ppc_ai.py → data/*.xlsx + SQLite TNA
```

## Entry points
- Web API: `backend/src/worker.py` (Cloudflare) / `src.app:app` (uvicorn local).
- Web UI: `frontend/src/main.tsx` → `App.tsx` (auth gate + routes).
- Legacy: `launchers/atlas_ppc_ai.bat` → `python -m streamlit run app\atlas_ppc_ai.py`.
- Bulk ingest: `backend/scripts/ingest_excel.py <data-dir>`.

## Frontend routes
`/` overview (single `/api/analytics/dashboard` call), `/orders` (+ drawer),
`/stages/:source` (yarn, yd, yd-wvg, greige, fdfp), `/cut-to-pack`, `/tna`,
`/uploads`, `/login`, `*` not found. Nav shows only Overview, Orders, TNA, Data in.

## Backend API (REPORT.md §4.4, matches routers/)
health, meta/filters, analytics/{dashboard,overview,stages,stage-rows,
delivery-trend,buyers,cut-to-pack}, orders (list/detail), tna
(summary/tasks/commitments/history + writes), uploads (list/excel),
assistant (status/chat streaming).

## Data flow
Excel → ingest (script or POST /api/uploads/excel; YD fabrics workbook expands to
3 sheets) → Supabase → PostgREST → analytics single-flight TTL cache
(CACHE_TTL_SECONDS=60, cleared on writes) → JSON → React (TanStack Query).

## Key design facts
- Auth optional: blank `VITE_SUPABASE_*` skips login; `AUTH_REQUIRED` defaults
  true when Supabase configured; `X-API-Key` accepted for scripts.
- Assistant (Ask ATLAS): read-only, OpenRouter streaming, compact production
  snapshot only (no DB access), `OPENROUTER_API_KEY` + model default
  `nvidia/nemotron-3.5-lightning:free`.
- KPI rule: order-level completion uses master `shipped_qty`, never sum of stage
  `delivered_qty` (double-count defect fixed — REPORT §10 #1).
- Not ported: legacy `readme/` document index and generated Excel report
  (modules/readme_knowledge.py, readme_report.py).
