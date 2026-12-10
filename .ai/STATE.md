# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Production performance pass on the Render backend.

## Verified problems (before fix)
- `/api/meta/filters` 12.8s, `/api/modules/yarn` 34s,
  `/api/tna/workspace` 95s / 22 MB, `/api/workflow` 1.7s, `/api/workflow/pos` 2s.
- Cause: no Redis on Render, so every response was rebuilt from paginated
  Supabase reads; workspace had no cache at all and was built twice per call.

## Fix implemented
- `response_cache` now has a 300 s in-process fallback when Redis is absent,
  plus `invalidate()`; `analytics.clear_cache()` clears it after ingest/TNA
  writes. Modules row cache moved onto it.
- `tna_workspace.build_workspace()` cached; router builds once, derives summary
  from the same rows, and paginates (default 200, max 1000). Frontend has
  Previous/Next controls. Workspace added to `scripts/warm_redis.py`.
- `compileall` and `npm run build` PASS.

## Next
- Commit/push (triggers Render auto-deploy), redeploy Cloudflare frontend,
  re-measure all GET endpoints on production and confirm sub-second responses.
