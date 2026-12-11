# Auto sheet-sync with critical alerts — implementation plan

**Gate: draft only. Do NOT build, deploy, or push until the owner gives the build command.**

## Goal
Owner links workbook(s) in OneDrive or Dropbox (Excel .xlsx). When a linked file changes, the system automatically re-ingests it through the existing pipeline (values in Orders/modules/workspace update with no manual upload). If something critical happens (sync failure, suspicious file, token expiry, time-critical orders), the owner gets an alert email.

## Decisions locked with owner (2026-12-11)
- Sheet location: Excel (.xlsx) in OneDrive or Dropbox (native Google Sheets out of scope).
- Scope: **all three uploads the owner currently maintains** (master meeting file + stage sheets) auto-sync — not master-only.
- Cadence default: **hourly** (matches the proven `cache-rewarm` job; confirm at build command).
- Critical-alert defaults in §4 apply unless owner changes them at build command.

## What already exists (reuse, do not rebuild)
- OAuth connect/callback, per-user token storage + refresh: `backend/src/routers/cloud_upload.py`, `backend/src/services/cloud_sync.py:get_valid_access_token`.
- Provider list/download for google/dropbox/onedrive: `cloud_sync.py:list_files*` / `download_file*` (xlsx only).
- Change detection: `cloud_sync` table keyed by (user_id, provider, cloud_file_id) with `last_modified`; `sync_user_files()` re-ingests only when modifiedTime moved.
- Ingest pipeline: `ingest_workbook(data, file_name, source, replace)` → batches, master-sheet detection, in-Worker lean rewarm + scoped invalidation (master fix, 2026-12-11). Row counts via `supabase.count()`.
- Email: `backend/src/services/mailer.py:send_email` (HTTP mail API works in Workers; SMTP does not) + `notifications` log table.
- Scheduler pattern: `.github/workflows/cache-rewarm.yml` hourly, secrets `API_KEY`/`SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY` already in repo.
- UI: `frontend/src/components/CloudFilePicker.tsx` on `Uploads.tsx` (manual one-shot ingest today).

## Gaps to close
1. Prod setup missing: `cloud_tokens`/`cloud_sync` DDL not yet run in Supabase; no OAuth client credentials set on the Worker.
2. No automatic trigger: `/api/cloud/sync` is per-signed-in-user and only called manually (`client.cloudSync()` has no call site). The API key resolves to the shared `"local"` user (`backend/src/auth.py:57`), so a scheduled call today finds no linked drive.
3. Current sync semantics ingest *every* detectable workbook in the drive root — must become linked-files-only.
4. No critical-change detection or alerting.
5. Large stage files (e.g. 60k-row YARN) cannot ingest inside one Worker invocation (500-row insert chunks × 120 > 50-subrequest cap → 1102, and replace already deleted old rows). Needs the safety guard in §3 and the Phase-2 contingency.

## Implementation steps
### 1. Schema (`backend/sql/schema.sql` + owner runs it in Supabase SQL editor)
- Extend `cloud_sync`: `auto_sync boolean not null default false`, `source text`, `last_status text` (ok/failed/skipped_guard), `last_error text`, `last_alert_at timestamptz`.
- No new tables.

### 2. Backend — linked files + system-wide sync (`cloud_upload.py`, `cloud_sync.py`)
- `POST /api/cloud/link` {provider, file_id, file_name, auto_sync} (signed-in user): upsert `cloud_sync` row, detect `source` from filename (reject undetectable), store current `modifiedTime` baseline without ingesting.
- `GET /api/cloud/links` (signed-in user): linked files with source, auto_sync, last_ingested, last_status/error.
- `DELETE /api/cloud/links/{provider}/{file_id}`: unlink (stop auto-sync; keep history row or delete — delete row, keep `upload_batches` history).
- `POST /api/cloud/sync-all` (**API_KEY only**, same trust as cache-admin): for every `cloud_sync` row with `auto_sync=true` across all users → resolve that user's token (`get_valid_access_token`) → compare provider modifiedTime vs stored → if changed, download + `ingest_cloud_file(..., replace=True)` → update `last_modified`, `last_ingested`, `last_status`. Per-file failures recorded (`last_status=failed`, `last_error`) and returned in the response summary; one bad file never blocks others.
- Refactor `sync_user_files()` to share the per-file sync core with `sync-all` (keep endpoint for compat, or remove after frontend migrates).

### 3. Safety guard before replace (`cloud_sync.py` / `ingest.py`)
- Before a sync ingest with `replace=True`, parse the workbook and count data rows per source (reuse existing parse in `ingest_workbook` preview path; avoid double-download).
- Compare against current `supabase.count()` for that fact table/source:
  - New rows < 50% of current → **block replace**: set `last_status=skipped_guard`, raise critical alert (§4), leave existing data untouched. (Legitimateshrinks ≥50% need a manual upload, which still works.)
  - Otherwise proceed; record previous/new counts in the batch result for the alert rules.
- Phase-2 contingency (only if validation §6 shows a real stage file exceeds Worker limits): move that provider's download+chunked push into the GitHub runner (read tokens via Supabase secrets, download provider-side, push via existing begin/batch/finish API with API_KEY). Do not build speculatively.

### 4. Critical alerts (`backend/src/services/alerts.py`, new)
- `notify_critical(kind, title, body, dedupe_key)`: always inserts a `notifications` row; emails via existing `mailer.send_email` to `ALERT_EMAILS` (new settings var, comma-separated; Worker secrets). If `MAIL_API_URL` unset, email is skipped gracefully (notification row still written) — never fail the sync over mail.
- Dedupe: skip if same `dedupe_key` alerted within 24h (`last_alert_at` on `cloud_sync`; business digest keyed by date).
- Rules (defaults — owner confirms at build command):
  1. Sync/ingest failure for a linked file → alert with error text (per file, deduped 24h).
  2. Row-count guard tripped (§3) → alert with old→new counts.
  3. Token refresh failure / provider revoked → alert “reconnect <provider> in Data in”.
  4. Stuck sync: file `modifiedTime` newer than `last_ingested` by >48h with failures → alert.
  5. Business-critical after a successful master ingest: orders with `ex_factory` within 7 days and `po_qty − shipped_qty > 0` → one digest email/day listing count + top 20 order numbers/buyers/dates.
- Routine successful syncs: no email (visible in Recent uploads + linked-files panel).

### 5. Scheduler (`.github/workflows/cloud-sync.yml`, new)
- Hourly `23 * * * *` (offset from rewarm's `:23` job is fine — same minute different workflow; or `:37` to sequence after. Use `37 * * * *`.) + `workflow_dispatch`.
- Steps: browser-UA `POST https://api.atlasppcworkflow.dpdns.org/api/cloud/sync-all` with `X-API-Key` secret → then run existing warm script full mode (`backend/scripts/warm_redis.py` — pages + precompute) so caches/precomputes are fresh after any ingest. Reuse existing secrets; timeout 30 min; concurrency group like cache-rewarm.
- If `API_KEY` secret absent: warn-and-skip like cache-rewarm.

### 6. Frontend (`CloudFilePicker.tsx`, `Uploads.tsx`, `api/client.ts`)
- In the picker, each file gets an **Auto-sync** toggle wired to link/unlink endpoints; linked state shown per file.
- Uploads page: “Linked for auto-sync” panel listing provider, file name, source, last synced time, status/error, unlink button. (`cloudSync()` client call replaced by new endpoints.)
- Keep manual one-shot ingest unchanged.

### 7. Settings/docs
- `settings.py`: `ALERT_EMAILS` (env, comma-separated). Document required Worker secrets in `wrangler.toml` comment block: `ONEDRIVE_CLIENT_ID/SECRET` or `DROPBOX_CLIENT_ID/SECRET`, `CLOUD_CALLBACK_URL=https://api.atlasppcworkflow.dpdns.org`, `MAIL_API_URL`, `MAIL_API_KEY`, `ALERT_EMAILS`.
- Update `.ai/STATE.md` + `.ai/HANDOVER.md` at build time.

## Owner one-time setup (prerequisites, in order)
1. Run the `cloud_sync` extension DDL in Supabase SQL editor (§1).
2. Create the OAuth app for the chosen provider (Dropbox: single app, redirect URI `https://api.atlasppcworkflow.dpdns.org/api/cloud/auth/dropbox/callback`; OneDrive: Microsoft Entra app with same redirect URI pattern) and `wrangler secret put` the client id/secret + `MAIL_API_*` (e.g. free Resend) + `ALERT_EMAILS`.
3. Sign in → Data in → Import from cloud → connect provider → link the three files with Auto-sync on.
4. Keep filenames detectable (must contain Yarn/YD/WVG/Greige/FDFP/Factory Plan/Meeting per existing detection) and the master sheet header signature intact (ORDER NO, PO QTY, EX FACTORY, PROCESS).

## Validation (at build time)
- Stub/unit tests: link/sync-all selection (only `auto_sync=true`), modifiedTime skip logic, <50% guard blocks replace, alert dedupe (24h), token-failure path. Existing stub-test style in Temp scripts; no backend test suite exists.
- Local TestClient with monkeypatched provider download (master fixture + truncated fixture).
- Live drill: link a test file → dispatch `cloud-sync.yml` → batch `completed`, Orders/filters reflect change, cache ready. Then truncate test file to <50% rows → sync blocked, data intact, critical email received. Then break token (disconnect in provider app) → reconnect alert.
- Largest real stage file: confirm hour-job completes within Worker limits; if not, trigger Phase-2 contingency (§3) before enabling that file's auto-sync.
- `npm run build`, backend compileall + app import; deploy Worker; verify prod frontend entry + `/api/health`.

## Risks / notes
- `replace=True` delete-then-insert is not atomic in the current pipeline; the <50% guard mitigates truncated-file disasters but a mid-ingest Worker death on a large file can still partial-load — batch status + guard + alerts make it visible and recoverable by re-sync/manual upload. Phase 2 removes the size risk entirely.
- Dropbox download currently passes the file `id` as the path argument (`cloud_sync.py:184`) — verify against real Dropbox API during validation; fix to `id:`-prefixed path if needed. OneDrive `/me/drive` only sees the connecting user's own drive (shared files need the owner as connected user).
- GitHub hourly cron can be delayed/dropped at peak times — acceptable for hourly cadence; the job is idempotent, next run catches up via modifiedTime comparison.
- Token storage is plaintext in `cloud_tokens` (service-role only, RLS on) — unchanged from existing design; note for owner awareness.

## Open defaults to confirm with the build command
- Hourly cadence OK? (vs 15-min Worker-cron variant — not recommended, see Phase-2 constraints)
- Alert recipients (`ALERT_EMAILS`) + mail provider (Resend free tier OK?)
- Business rule: ex-factory ≤7 days with balance > 0 — threshold right?
- Provider: Dropbox or OneDrive for the owner's account?
