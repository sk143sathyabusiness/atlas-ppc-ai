# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Full support for `FDFP STATUS.xlsx`, `YD Fabrics Status.xlsx`, and `OVER ALL FACTORY PLAN.xlsb` (backend + frontend).

## Completed
- `backend/src/services/ingest.py` & `backend/scripts/ingest_excel.py`:
  - Added column aliases for FDFP, Washing, GADA, OCR, Yarn, YD, YD-Wvg, short/Shortage, Tough.
  - Added multi-sheet expansion (`EXTRA_STAGE_SHEETS`) so secondary sheets append (`replace=False`) with `payload._sheet` instead of overwriting the primary sheet.
  - Added `FACTORY_PLAN` source detection and `.xlsb` parsing via `pyxlsb` (`_read_all_sheets`, `_flatten_factory_plan_sheets`).
- `backend/src/routers/uploads.py`: `/api/uploads/excel` and `/api/uploads/preview` now accept `.xlsb`.
- `backend/requirements-docker.txt` & `backend/pyproject.toml`: added `pyxlsb>=1.0.10,<2.0`.
- `backend/sql/schema.sql`: added `public.fact_factory_plan`.
- `backend/src/services/factory_plan.py` & `backend/src/routers/factory_plan.py`: added `GET /api/factory-plan`.
- `backend/src/services/modules.py`: `fdfp` and `yd` modules now surface Washing, GADA, YD-FDFP, OCR, Shortages, and Tough orders.
- `frontend/src/pages/FactoryPlan.tsx`, `Uploads.tsx`, `App.tsx`, `Layout.tsx`, `types.ts`, `client.ts`, `hooks.ts`, `source.ts`: added `/factory-plan` page and `.xlsb` + multi-sheet browser upload support.

## Verification
- `compileall` on `backend/src` and `backend/scripts`: PASS.
- `npm run build` (`tsc -b && vite build`) in `frontend/`: PASS.
- `ingest.preview_workbook`: FDFP (4,151 rows), YD (2,461 rows), FACTORY_PLAN (3,072 rows) PASS.

## Next
- Run `backend/sql/schema.sql` (`fact_factory_plan` section) in Supabase SQL Editor, then upload the 3 workbooks via Data in.
