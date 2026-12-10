# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Render backend connected to the Cloudflare frontend and verified.

## Verified progress
- Render Web Service `https://atlas-ppc-ai.onrender.com`: `/api/health` 200,
  database connected, `/api/workflow` 200, `/api/workflow/pos?stage=yarn|all` 200.
- Cloudflare frontend rebuilt with `VITE_API_URL=https://atlas-ppc-ai.onrender.com`
  and deployed (`60710f09`). Production JS bundle contains the Render URL.
- Render currently has **no Redis env vars** (`/api/cache/status` enabled=false),
  so the bounded-query fallback serves workflow and PO data (500 rows/source).

## Blockers / next
- Add `REDIS_HOST/PORT/USER/PASSWORD` to the Render dashboard for full data,
  then run `scripts/warm_redis.py --base-url https://atlas-ppc-ai.onrender.com`
  locally with REDIS_* and API_KEY env set.
- `fact_master` remains empty until a real master workbook is ingested.
- Optional: add `api.atlasppcworkflow.dpdns.org` as a Render custom domain and
  point that Cloudflare CNAME at Render if the old domain should stay in use.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
