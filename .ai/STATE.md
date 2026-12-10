# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Server-side Excel parse for the Render backend + frontend preview. Built and
  browser-verified; commit/push and redeploy pending.

## Verified progress
- Local backend fixed: `.venv` rebuilt with system site packages, CORS includes
  dev ports 5173–5175, workflow endpoints no longer scan all 200k rows when
  Redis is absent (`/api/workflow` and `/api/workflow/pos` now 200 locally).
- New `POST /api/uploads/preview`: parses a sample (20 rows) without DB writes.
  New frontend "Server parse" mode in Uploads.tsx: posts the file to the existing
  `/api/uploads/excel`, shows sheet/row summary and preview table.
- `compileall` and `npm run build` PASS; browser check showed parsed sample
  with PO-9/Buyer T from a generated workbook.

## Blockers
- Render service still not created; `render.yaml` is ready.
- `fact_master` still empty until a real master workbook is ingested.
- After an upload, Redis page/response caches must be refreshed with
  `scripts/warm_redis.py`.

## Next
- Commit and push, redeploy backend Worker and frontend, verify prod endpoints.
