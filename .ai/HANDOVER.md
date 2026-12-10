# Handover

Updated: 2026-12-10

## Changed files
- `backend/src/services/ingest.py`: `preview_workbook()` (sample parse, no writes).
- `backend/src/routers/uploads.py`: `POST /api/uploads/preview`.
- `backend/src/services/workflow.py`: local/no-Redis fallback with bounded
  per-stage queries; fixed order_no/buyer lookup in PO aggregation.
- `backend/src/settings.py`: dev CORS ports.
- `frontend/src/api/client.ts`, `lib/types.ts`, `pages/Uploads.tsx`:
  server-parse mode, preview table, query invalidation after ingest.

## Verification
- `py -3 -m compileall -q src` PASS; `npm run build` PASS.
- Unit check of `preview_workbook` with a generated workbook PASS.
- Browser: Server parse mode + file select showed "Parsed sample · Yarn",
  1 row, PO-9 / Buyer T.

## Deployment sequence
1. Commit and push.
2. `wrangler deploy` from `backend/` (Cloudflare Worker remains live API until
   Render service is created).
3. `npm run build && wrangler deploy` from `frontend/`.
4. Verify `GET /api/workflow/pos?stage=all` and `/api/uploads/preview` routing.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
