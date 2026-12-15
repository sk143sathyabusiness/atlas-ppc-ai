-- Shared sidebar order for every signed-in user.
-- One row only (key = 'sidebar_order'), about 1 KB. Safe to run more than once.
--
-- NOTE: the SQL editor login on this project has no CREATE rights, so run is
-- expected to fail there. The working path is the Supabase dashboard:
-- Table Editor > New table > app_settings with columns
--   key        text, primary key
--   value      jsonb, default {}
--   updated_at timestamptz, default now()
--   updated_by text, default ''
-- The backend uses the service role key, so Row Level Security settings do
-- not matter for this table (the browser never reads it directly).
-- No row insert is needed: the first save creates the row (upsert).

create table if not exists public.app_settings (
    key        text primary key,
    value      jsonb not null default '{}'::jsonb,
    updated_at timestamptz not null default now(),
    updated_by text not null default ''
);
