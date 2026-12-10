# Handover

Updated: 2026-12-10

## Render form values (plain Web Service)
- Name: `atlas-ppc-ai` · Branch: `main` · Region: Singapore · Compute: Free
- Recommended Language: **Python**. Build `pip install -r requirements-docker.txt`,
  Start `uvicorn src.app:app --host 0.0.0.0 --port $PORT`.
- If Language is **Docker**: Root Directory `backend`, Dockerfile Path
  `./Dockerfile`, Docker Command blank. `backend/Dockerfile` now uses
  `CMD ["sh","-c","uvicorn src.app:app --host 0.0.0.0 --port ${PORT:-8080}"]`
  so Render's PORT is honoured.
- Health Check Path: `/api/health` (never `/healthz`).
- Secret Files: not needed; set env vars in the dashboard instead.
- Env vars: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `API_KEY`,
  `REDIS_HOST`, `REDIS_PORT`, `REDIS_USER`, `REDIS_PASSWORD`,
  `CORS_ORIGINS=https://atlasppcworkflow.dpdns.org,https://www.atlasppcworkflow.dpdns.org`
  (plus optional mail/assistant vars).
- Auto-Deploy: On Commit. Pre-Deploy: blank.

## Reminders
- No secrets in repo; do not read `.env`; no further package installs.
- Untracked `atlas logo.jpeg` intentionally left uncommitted.
