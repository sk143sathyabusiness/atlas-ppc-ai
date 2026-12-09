# Current state

Updated: 2026-12-07 · branch `main` · clean except untracked `.ai/`, `AGENTS.md`

## Active task
- Project-memory initialisation (this session): baseline established, all
  `.ai/` files populated from verified sources. No application code touched.

## Verified progress
- Docs read: README.md, ARCHITECTURE.md, REPORT.md, AGENTS.md; structure
  cross-checked against `frontend/src`, `backend/src`, `modules/`, `launchers/`.
- Legacy app: `app/atlas_ppc_ai.py` = 11,976 lines; modules present.
- Web product complete per docs: 7 frontend pages, 7 backend routers,
  5 services, schema.sql, ingest script, wrangler configs, Dockerfile.
- Repo: 2 commits (latest: "Cut dashboard latency and add the in-app Ask ATLAS
  assistant."), **no git remote**, Python 3.14.10, Node v26.13.0.
- Prior verification (REPORT §11, historical): frontend build + backend
  compileall passed; corroborated by `frontend/dist/` and cpython-314 `.pyc`.
- No test suite exists anywhere in the repo.

## Blockers
- `data/` and `readme/` are empty (READMEs only) — no real workbooks on this
  machine; ingest and legacy app cannot be exercised end-to-end here.
- Live verification blocked on external accounts (Supabase, Cloudflare,
  OpenRouter) — credentials must not be read from `.env`.

## Next
- Re-run `npm run build` and `compileall` to refresh the build baseline, then
  pick a backlog item from `.ai/TASKS.md`.
