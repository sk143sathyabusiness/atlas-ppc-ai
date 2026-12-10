# Handover

Updated: 2026-12-10

## Changed files
- Backend: `src/services/workflow.py` (stage PO aggregation, precomputed cache),
  `src/routers/workflow.py` (`GET /api/workflow/pos`), `scripts/warm_redis.py`
  (precompute `workflow:pos:*`).
- Frontend: `pages/Workflow.tsx` (horizontal branching org-chart, completion
  bars, stage-click PO panel, PO picker), `components/Layout.tsx` and
  `auth/RoleContext.tsx` (flow-ordered sidebar, TNA group), `api/client.ts`,
  `api/hooks.ts`, `lib/types.ts`.
- Root: `render.yaml` (Render Blueprint for the FastAPI backend).

## Verification
- `py -3 -m compileall -q src scripts` PASS; `npm run build` PASS.
- PO aggregation unit check PASS (stage/overall %, current stage, stage lists).
- Local API smoke: `/api/workflow/pos?stage=all` 200 with stale hint, bogus stage 422.
- Browser (agent-browser) confirmed sidebar numbering/order, 6 stage cards with
  completion %, expand toggles, and PO table after clicking Dyeing.

## Render migration steps (not executed, no credentials)
1. Create a Render Blueprint web service from `render.yaml` (plan free).
   Env vars with `sync: false` must be entered in the Render dashboard;
   never commit them. `CORS_ORIGINS` already lists the Cloudflare domains.
2. Set `REDIS_HOST/PORT/USER/PASSWORD` to the existing Redis instance.
3. Rebuild the Cloudflare frontend with `VITE_API_URL=https://<render-service>.onrender.com`.
   Vite bakes this at build time; no runtime switch exists.
4. Run `python scripts/warm_redis.py --base-url https://<render-service>.onrender.com`
   with REDIS_* and API_KEY env set to refresh all cached payloads.
5. Keep the Cloudflare Worker API deployed as rollback until Render is verified.
   Note: Render free services sleep after inactivity; first request can be slow.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
