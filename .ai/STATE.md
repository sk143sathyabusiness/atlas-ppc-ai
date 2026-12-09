# Current state

Updated: 2026-12-09 · branch `main` · remote `origin` = github.com/sk143sathyabusiness/atlas-ppc-ai

## Active task
- Release Phases 1–4 complete and verified locally; committing, pushing and
  deploying (frontend + backend Workers) this session.

## Verified progress
- Phase 1 redesign: Geist/Geist Mono woff2 self-hosted, design tokens +
  animation layer (ease-micro, grain, reveal stagger, reduced-motion),
  component polish, ATLAS logo (sidebar/mobile/login/favicon), theme-color.
- Phase 2: `buyer_contacts`, `share_links` + services, `/api/contacts*`
  router (CRUD, token generate/revoke/send with copy-link fallback), SMTP +
  HTTP mail API (`MAIL_API_URL`) with lazy stdlib imports, `QUERY_OFFICIALS`
  ladder env.
- Phase 3: public `/portal/:token` (route outside auth gate), portal GET +
  raise-query endpoints, token resolve with 30-day expiry.
- Phase 4: queries workflow (Open→Acknowledged→Escalated→Resolved→Closed,
  `TRANSITIONS` matrix), events history, escalation notifications, staff
  inbox `Queries.tsx` + `Contacts.tsx`.
- Security hardening (this session): removed anon RLS read policies on the
  5 PII/token tables (RLS stays enabled, service-role only); gated all PII
  reads behind `require_write_access` (401 without token); status-filter
  whitelist (400); CR/LF header-injection strip in `mailer._safe_header`;
  portal open-query cap 20 (429).
- Verification evidence: `npm run build` OK (740 modules, index-BtrqUz1U.js
  924 kB); `compileall -q src` OK; uvicorn smoke: gated endpoints 401,
  portal bad token → 404/503, `status=Bogus` rejected, subject sanitize
  unit-checked; browser (agent-browser): login page renders with logo,
  `/portal/not-a-real-token` shows "This link is not valid" error state.
- Secret scan of changed files clean (no keys/tokens).

## Blockers
- Supabase schema NOT yet applied: user must run the appended block of
  `backend/sql/schema.sql` (5 tables + indexes + RLS, no anon policies) in
  the SQL editor before contacts/queries/portal work against real data.
- Post-auth browser verification (Contacts/Queries pages) pending — no
  login credentials available to this agent.
- Known limits (documented, not fixed): no rate limiting (Workers
  stateless), `uploads.py:47` reads whole file into Worker memory, dev
  CORS allows `*`.

## Next
- After push/deploy: user applies schema, logs in, exercises Contacts /
  Queries / share-link / portal flows live; record results in
  `.ai/TESTING.md`.
