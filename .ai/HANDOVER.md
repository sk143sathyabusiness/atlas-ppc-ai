# Handover

Updated: 2026-12-10

## Changed files
- `backend/src/services/workflow.py`: industry stage tree, sub-steps, stage-weighted
  flow progress, `shipment_pct`.
- `frontend/src/lib/types.ts`, `frontend/src/pages/Workflow.tsx`: new columns and
  labels for Flow / Ship percentages.
- `render.yaml`: Render Blueprint for the FastAPI backend (added earlier).

## Verification
- `py -3 -m compileall -q src scripts` PASS; `npm run build` PASS.
- Unit check of weighted progress PASS; browser click on stage shows PO table
  with Stage / Flow / Ship columns.

## Deployment sequence
1. Commit and push.
2. `wrangler deploy` from `backend/`.
3. From `backend/`: `py -3 -c "import sys; sys.path.insert(0,'src'); from services import workflow; print(len(workflow.stage_positions()['all']['orders']))"`
   to refresh Redis payloads (uses existing env, no secrets printed).
4. `npm run build && wrangler deploy` from `frontend/`.
5. Verify `GET /api/workflow/pos?stage=all` and the workflow page on prod.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
