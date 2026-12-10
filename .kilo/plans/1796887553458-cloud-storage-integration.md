# Cloud Storage Integration Plan

## Goal
Allow users to upload Excel workbooks directly from cloud storage providers (Google Drive, Dropbox, OneDrive, Mega) and reflect live updates when files change in those providers.

## Current State
- Frontend (`frontend/src/api/client.ts`) uploads via multipart to `/api/uploads/excel`
- Backend (`backend/src/routers/uploads.py`) reads `UploadFile`, ingests via `ingest_workbook`
- Source detection via `src/lib/source.ts` based on filename
- No cloud storage integration exists

## Design Decisions

### 1. Supported Providers
- Google Drive (OAuth 2.0)
- Dropbox (OAuth 2.0)
- OneDrive (Microsoft Graph OAuth 2.0)
- Mega (API key / anonymous)

### 2. Architecture
- **Auth**: Each provider requires OAuth. Store tokens encrypted in Supabase or backend env.
- **File picker**: Frontend opens provider file picker, user selects a .xlsx/.xlsm/.xlsb file.
- **Download**: Backend fetches file bytes from provider via file ID, then runs existing `ingest_workbook`.
- **Live sync**: Poll provider for file changes (webhooks not reliable on free tier); on each dashboard load, check last-modified against stored file ID; re-ingest if newer.
- **File ID mapping**: Store mapping `upload_batch -> cloud_provider -> cloud_file_id -> last_modified` in Supabase `upload_batches` (add columns) or new `cloud_sync` table.

### 3. Backend Changes
- New router: `backend/src/routers/cloud_upload.py`
  - `GET /api/cloud/providers` — list configured providers
  - `GET /api/cloud/auth/{provider}` — initiate OAuth redirect
  - `GET /api/cloud/auth/{provider}/callback` — OAuth callback, store token
  - `GET /api/cloud/files/{provider}` — list files in provider
  - `POST /api/cloud/ingest/{provider}/{file_id}` — download + ingest existing pipeline
  - `GET /api/cloud/sync` — poll for changed files, auto-ingest
- New service: `backend/src/services/cloud_sync.py` — polling + download logic
- Add columns to `upload_batches`: `cloud_provider`, `cloud_file_id`, `cloud_last_modified`
- Env vars: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `DROPBOX_CLIENT_ID`, `DROPBOX_CLIENT_SECRET`, `ONEDRIVE_CLIENT_ID`, `ONEDRIVE_CLIENT_SECRET`, `MEGA_API_KEY`, `CLOUD_CALLBACK_URL`

### 4. Frontend Changes
- `frontend/src/lib/cloud.ts` — provider config + OAuth URL builder
- `frontend/src/components/CloudFilePicker.tsx` — provider-select + file list modal
- `frontend/src/pages/Uploads.tsx` — add "Import from cloud" button alongside local upload
- Reuse existing `/api/uploads/excel` flow after download (backend handles)

### 5. Validation
- Only .xlsx/.xlsm/.xlsb accepted (same validation as local upload)
- Source auto-detected from filename (existing `detectSource`)
- Provider tokens refreshed via refresh tokens where available

## Risks
- OAuth callback URLs must match provider dashboard exactly
- Free-tier provider rate limits on polling
- Mega has no official web OAuth; may require anonymous links only
- Large files: download to backend memory before ingest — cap size

## Rollout
1. Backend: add cloud router, service, env vars, DB columns
2. Frontend: add cloud components, wire into Uploads page
3. Deploy backend + frontend together
4. Test each provider OAuth flow end-to-end

## Open Questions
- Which provider should be implemented first? (recommended: Google Drive)
- Should cloud file sync be automatic (polling) or manual (user clicks "sync")?