# Handover

Updated: 2026-12-10

## Changed files
- `backend/src/services/ingest.py`: `_detect_header_row()` and use of auto
  detection in `_read_rows`, `preview_workbook`, `ingest_bytes`.
- `frontend/src/components/ui.tsx`: ErrorNote shows string error details.
- `frontend/src/pages/Uploads.tsx`: YD sheet name mapping.
- `frontend/src/lib/supabase.ts`: VITE_DISABLE_AUTH dev-only escape hatch.

## Verification
- Failing case (header at row 4) reproduced before fix, passes after fix.
- Browser: server preview on YD workbook with header at row 4 succeeded;
  bad workbook showed "Could not find an order/design column..." instead of
  "Something went wrong."
- `py -3 -m compileall -q src` PASS; `npm run build` PASS.

## Deployment sequence
1. Commit and push.
2. `wrangler deploy` from `backend/`, then `wrangler deploy` from `frontend/`.
3. Verify `POST /api/uploads/preview` on prod with the user's workbook.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
