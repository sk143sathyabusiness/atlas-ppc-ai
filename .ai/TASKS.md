# Tasks

## Done
- [x] Establish project baseline and requirements (2026-12-07): docs read,
  structure verified against source, `.ai/` memory populated.

## Backlog (from REPORT.md §13 / ARCHITECTURE.md §7 — priority order)
- [ ] Re-run verification after baseline: `frontend: npm run build`,
  `backend: python -m compileall -q src scripts` (last recorded pass is
  historical — REPORT §11; not re-run since memory init).
- [ ] Verify deployed/local stack end-to-end: Supabase schema + ingest + login
  + attributed writes (needs external accounts; unverified).
- [ ] Test Cloudflare Python Worker outbound HTTP (`/api/health` database
  connected) — fall back to `backend/Dockerfile` container if blocked.
- [ ] Assistant hardening: per-user rate limit before wide rollout
  (endpoint currently unauthenticated like other read routes).
- [ ] Port remaining legacy depth: `readme/` document index + Excel report
  export; YD/YD-Wvg drill-down columns if planners need them.
- [ ] Optional: route-level React.lazy (886 kB bundle, mostly Recharts).
- [ ] Optional: auth roles (planner / process owner / admin).
- [ ] First push to a Git remote (repo is local-only; no remote configured).

## Out of scope / do not do
- Do not delete `app/`, `modules/`, `archive/`, `notebooks/` until web app signed off.
- Deployment requires explicit user approval.
