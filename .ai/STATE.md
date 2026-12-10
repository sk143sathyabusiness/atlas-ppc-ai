# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Fix "Cannot reach the API at Render URL" in the browser.

## Root cause
- Render API itself was healthy (`/api/health` 200 in 690 ms) and DNS resolved.
- Browser requests were blocked because the API returned **no**
  `Access-Control-Allow-Origin` for `https://atlasppcworkflow.dpdns.org`:
  Render has no CORS_ORIGINS env var, and the code default only listed local
  dev ports. The frontend client catches the failed fetch and shows
  "Cannot reach the API...".

## Fix
- `backend/src/settings.py`: production Cloudflare domains are now always
  included in `CORS_ORIGINS` (default and appended to any env value).
- Verified locally: GET + OPTIONS preflight return
  `Access-Control-Allow-Origin: https://atlasppcworkflow.dpdns.org`.
- `compileall` PASS.

## Blockers / next
- Render must deploy the new commit; earlier auto-deploy polls still showed
  the old build. If needed: Render dashboard → Manual Deploy → Deploy latest
  commit, or provide a Deploy Hook URL.
- Render still has no Redis env vars; bounded-query fallback is active.
