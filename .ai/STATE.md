# Current state

Updated: 2026-12-10 · branch `main` · remote `origin` = github.com/sk143sathyabusiness/atlas-ppc-ai

## Active task
- Workflow branching diagram + PO drill-down + sidebar reorder built and browser-verified.
- Render backend blueprint added; deployment pending user's Render account.

## Verified progress
- Sidebar order: Workflow map, Overview, Orders, Yarn, YD, Greige, FDFP,
  Cut to pack, Production flow, Sources, TNA workspace, TNA inbox, Data in,
  Contacts, Queries. Verified in browser.
- Workflow page: horizontal org-chart with elbow connectors, 6 stages,
  topic branches, per-stage completion % bars. Browser click on Dyeing opened
  PO panel with stage % and overall % columns. PO picker options render.
- New `GET /api/workflow/pos?stage=<id|all>`: precomputed in Redis by the warmer;
  returns stale empty (no Worker compute) until warmed. Validation 200/422 checked.
- `compileall`, `npm run build` PASS. Unit check of PO aggregation PASS.
- Browser verification used a temporary local demo API + vite (no credentials);
  no production data changed.

## Blockers
- `fact_master` is still empty: PO drill-down will be empty until a master
  workbook is ingested and `scripts/warm_redis.py` is re-run.
- Render deploy not done: needs the user's Render account and env values.
  Cloudflare Worker API remains the live backend until switched.

## Next
- Commit and push. Then user creates the Render web service from `render.yaml`,
  fills env vars, warms Redis against the Render URL, and rebuilds the
  Cloudflare frontend with `VITE_API_URL` pointing at Render.
