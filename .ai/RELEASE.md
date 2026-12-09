# Release readiness

State as of 2026-12-07 (baseline; historical evidence from REPORT.md, not
re-verified this session).

- [x] Requirements verified — README.md, ARCHITECTURE.md, REPORT.md read and
      cross-checked against source tree.
- [x] Build passes — historical: `frontend npm run build` + backend
      `compileall` passed 2026-12-07 per REPORT §11; `dist/` and `.pyc`
      artifacts corroborate. **Pending re-run on current checkout.**
- [ ] Unit and integration tests pass — no automated test suite exists.
- [ ] Security and dependency review — not performed. Secrets handling looks
      correct by inspection (`.gitignore` covers `.env`, keys only in env
      vars), but no audit done. `.env` contents never read.
- [ ] Error handling and performance verified — historical smoke checks only
      (REPORT §11); no latency benchmark.
- [x] Documentation updated — README, ARCHITECTURE, REPORT current as of
      2026-12-07; `.ai/` memory initialised.
- [x] Deployment configuration reviewed — wrangler.jsonc, wrangler.toml,
      Dockerfile, schema.sql present and match docs (Cloudflare Python Worker
      outbound HTTP still unproven — see ISSUES #1).
- [ ] Backup and rollback tested — not tested.
- [ ] Human release review — not done.

Production deployment requires separate user approval (AGENTS.md policy).
Known pre-release gaps: rate limiting on assistant, live Supabase/Cloudflare
verification, missing test suite.
