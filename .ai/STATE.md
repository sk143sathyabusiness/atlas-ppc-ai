# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Upload failure for "YD Fabrics Status.xlsx" diagnosed and fixed; shipping now.

## Verified progress
- Root cause: backend assumed a fixed header row (YD default row 2); the actual
  workbook had the header lower, so `normalize_rows` failed. The frontend then
  turned the error string into a generic "Something went wrong" via ErrorNote.
- `ErrorNote` now renders string errors verbatim.
- `ingest.py` auto-detects the header row from ORDER/PO + qty/buyer columns,
  falling back to configured defaults. Verified with header at rows 2 and 4.
- Browser mode maps a sheet literally named "YD" to source YD.
- Local dev backend (port 8011, detached) runs with AUTH_REQUIRED=false; Vite
  (port 5173) runs with VITE_DISABLE_AUTH=true. Browser confirmed preview for
  a header-row-4 YD workbook and a real error message for a bad workbook.
- `compileall`, `npm run build` PASS.

## Blockers
- Render service still not created; Cloudflare Worker remains live API.
- `fact_master` still empty until a real master workbook is ingested.

## Next
- Commit/push, redeploy backend + frontend, verify prod preview endpoint.
