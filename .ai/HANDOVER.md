# Handover

Updated: 2026-12-10

## Render setup (plain free Web Service, no Blueprint)
- Create Web Service from GitHub repo `atlas-ppc-ai`, region default.
- Root Directory: `backend`
- Runtime: Python 3
- Build Command: `pip install -r requirements-docker.txt`
- Start Command: `uvicorn src.app:app --host 0.0.0.0 --port $PORT`
- Health Check Path: `/api/health`
- Plan: Free (sleeps when idle; first request after sleep can be slow).
- Env vars (set in Render dashboard, never in repo): `SUPABASE_URL`,
  `SUPABASE_SERVICE_ROLE_KEY`, `API_KEY`, `REDIS_HOST`, `REDIS_PORT`,
  `REDIS_USER`, `REDIS_PASSWORD`, `PORTAL_BASE_URL`, `OPENROUTER_API_KEY`,
  `MAIL_API_URL`, `MAIL_API_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
  `SMTP_PASSWORD`, `SMTP_FROM`, `QUERY_OFFICIALS`.
- `CORS_ORIGINS` must include `https://atlasppcworkflow.dpdns.org` and
  `https://www.atlasppcworkflow.dpdns.org`.
- `render.yaml` remains valid for anyone using a Blueprint instead.

## Code audit for Render
- No Cloudflare-only imports in `backend/src`; `worker.py`/`wrangler.toml` are
  only used by the Worker deployment.
- Local Render-style start (`PORT=8020`) verified: `/api/health` 200.
- Upload parsing (`/api/uploads/excel`, `/api/uploads/preview`) is safe on
  Render; the browser-batch path remains for the Worker free plan.
- After each data change, run `scripts/warm_redis.py` locally against the
  Render URL with REDIS_* and API_KEY env set; free Render cannot be relied on
  for the 200-page cold warm.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
