# Project

## Objective
- ATLAS PPC AI: production-control ("PPC") analytics for a garment/knit factory.
- Turns daily Excel status workbooks into order dashboards, stage progress, cut-to-pack
  reporting, a TNA (Time & Action) workspace and an AI assistant.
- Two products coexist: legacy Streamlit app (local reference) and a deployable
  web console (React + FastAPI + Supabase on Cloudflare). Nothing deleted.

## Stack and conventions (verified against source)
- Legacy: `app/atlas_ppc_ai.py` (11,976 lines measured; docs say ~13,000 — minor
  discrepancy) + `modules/` (readme_knowledge, readme_report, tna_workspace_store)
  + `launchers/*.bat`. Streamlit, pandas, openpyxl, agno/OpenRouter. SQLite TNA
  store at `%LOCALAPPDATA%\AtlasPPCAI\tna_workspace.sqlite3`.
- Frontend: React 18 + TypeScript + Vite + Tailwind + Recharts + TanStack Query +
  React Router + @supabase/supabase-js. Scripts: dev / build (tsc -b && vite build)
  / preview / deploy. No lint or test script.
- Backend: FastAPI + httpx (PostgREST) + openpyxl + Pydantic; `src/app.py` factory,
  routers (health, meta, analytics, orders, tna, uploads, assistant), services
  (analytics, assistant, ingest, normalise, tna), `worker.py` ASGI entry,
  `scripts/ingest_excel.py`, `sql/schema.sql`, wrangler.toml + Dockerfile fallback.
- Data: Supabase Postgres (upload_batches, fact_master, fact_process, tna_* tables,
  views, RLS). Excel is the only input format.
- Docs: README.md (setup/hosting), ARCHITECTURE.md (split design), REPORT.md
  (single-source technical overview, dated 7 Dec 2026).
- Secrets: root `.env` exists (never read/committed); `.gitignore` excludes `.env*`
  (except `.env.example`), `data/*.xlsx`, `.venv/`, `node_modules/`, `dist/`.
- Environment observed: Windows, Node v26.13.0, Python 3.14.10, branch `main`,
  no git remote configured, 2 commits.
