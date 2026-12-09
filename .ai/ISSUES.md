# Issues

Symptoms, evidence, failed approaches and next steps.

## Open (from REPORT.md §13, verified as documented status — not re-tested)
1. Cloudflare Python Worker outbound HTTP unproven (uploads/auth need it).
   Next: hit `/api/health` after deploy; container fallback if error.
2. No automated test suite — smoke scripts only. Next: add real tests if
   the project starts active development.
3. No latency benchmark; optimisations are structural only.
4. Assistant endpoint unauthenticated + every question costs an LLM call.
   Next: rate limit before rollout.
5. `readme/` index and Excel report export not ported to the web app.
6. YD / YD-Wvg stage pages shallower than legacy drill-downs.
7. Cache staleness up to CACHE_TTL_SECONDS (60s) for reads.

## Observed this session (2026-12-07)
- `data/` and `readme/` contain only README.md — source workbooks and
  documents are absent on this machine, so ingest and legacy app cannot
  load real data here.
- Committed `.venv` is stale per README §7 (but root has a `.venv` dir and
  `py` resolves Python 3.14.10; backend was compiled with cpython-314 —
  backend appears runnable with the system Python).
- Doc line-count discrepancy: legacy app measures 11,976 lines vs ~13,000
  in README/13,199 in REPORT (cosmetic; likely includes/excludes blanks).
- No git remote; `.ai/` and `AGENTS.md` are untracked (expected — do not
  commit unless asked).

## Closed (REPORT §10 — fixed in prior pass, evidence in report)
Double-counted KPIs, YD multi-sheet upload loss, case-sensitive sheet match,
Supabase ConnectError 500s, boot-screen hang on session error, stale TNA order
lookup, naive/aware datetime crash in overdue decoration, unencoded stage
links, `.gitignore`/`.gitattributes` gaps. 15 defects total.
