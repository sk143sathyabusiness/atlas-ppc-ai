# Testing

Record date, exact command, outcome and sanitized evidence.

## 2026-12-07 — baseline session
- No tests run this session (memory-initialisation task only).
- Test assets found: **none** — no test files under `frontend/src`,
  `backend/src`, `backend/scripts`; no test/lint scripts in
  `frontend/package.json` (only dev/build/preview/deploy); no pytest config.

## Historical verification (REPORT.md §11, dated 7 Dec 2026 — trusted as
documentation, NOT re-run; mark as unverified until re-executed)
- `npm run build` in `frontend/` — passed (735 modules, 886 kB JS / 248 kB gzip).
  Corroborated indirectly: `frontend/dist/` exists with built assets.
- `python -m compileall -q src scripts` in `backend/` — passed. Corroborated
  indirectly: `__pycache__/*.cpython-314.pyc` present throughout `backend/src`.
- Stubbed-Supabase analytics smoke, dashboard cache check, assistant
  context/streaming mocks, ingest smoke, multi-sheet ingest, 401 write-guard
  test, 503 on Supabase outage — all reported passing in REPORT §11.

## Pending / unverified
- [ ] `cd frontend && npm run build` re-run on this machine.
- [ ] `cd backend && python -m compileall -q src scripts` re-run.
- [ ] Any live run (needs `.env` credentials + Supabase; secrets must not be read).
- [ ] End-to-end upload of real factory workbooks (workbooks absent locally).
- [ ] Unit/integration test suite — does not exist yet.
