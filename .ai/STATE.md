# Current state

Updated: 2026-12-10 · branch `main` · remote `origin` = github.com/sk143sathyabusiness/atlas-ppc-ai

## Active task
- Redis cache + batched upload + workflow tree + roles shipped to production;
  commit and push pending this session.

## Verified progress
- Redis cache: 200 fact_process pages + 1 master page, precomputed dashboard /
  filters / stage / module / workflow payloads. Prod `/api/cache/status`
  connected true; dashboard 698 ms; all previously failing analytics endpoints
  now 200.
- Batched upload: browser parses .xlsx (`xlsx`, lazy chunk) and POSTs 500-row
  batches to `/api/uploads/begin|batch|finish`; Worker never parses a workbook.
  `compileall` and `npm run build` PASS (xlsx split into 429 kB lazy chunk).
- Workflow tree: `services/workflow.py` + `/api/workflow` produce a six-stage
  hierarchical tree with live figures; prod 200 in 3.3 s, 6 stages.
- Sidebar rebuilt into grouped sections (Workflow / Execution / Production
  stages / Data & people), added Workflow map + Cut to pack links, `/` search.
- Roles: client/buyer/merchandiser/coordinator via `auth/RoleContext.tsx`
  (localStorage view preference, not server-side security). View-only roles
  hide staff nav and disable uploads. Backend auth unchanged.
- Deploys: backend `4768bb82`, frontend `0b1945de`. Frontend root 200.
- No credentials in repo (grep clean).

## Blockers
- `fact_master` is still empty: no master workbook ingested. Existing 200k
  rows are synthetic YARN test data.
- Browser walkthrough blocked by login gate (no credentials); verification
  done via API + build instead.
- Redis cache refresh remains manual (`scripts/warm_redis.py`) after uploads.

## Next
- Commit and push; then live role/workflow walkthrough with user credentials.
