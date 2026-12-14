-- ATLAS PPC AI — Supabase / Postgres schema
-- Run once in the Supabase SQL editor, then re-run safely after updates.
-- Ingestion is idempotent per upload batch: batches are deleted before re-insert.

create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------------------
-- Upload audit
-- ---------------------------------------------------------------------------
create table if not exists public.upload_batches (
    id            uuid primary key default gen_random_uuid(),
    file_name     text not null,
    source        text not null,
    status        text not null default 'processing'
                  check (status in ('processing', 'completed', 'failed')),
    row_counts    jsonb not null default '{}'::jsonb,
    error         text,
    created_at    timestamptz not null default now(),
    completed_at  timestamptz
);

create index if not exists idx_upload_batches_created
    on public.upload_batches (created_at desc);

-- Supports the free-tier pruning in services/ingest.py: stale `processing`
-- rows are auto-failed and old `failed` rows deleted (see UPLOAD_LOG_* env).
create index if not exists idx_upload_batches_status_created
    on public.upload_batches (status, created_at);

-- ---------------------------------------------------------------------------
-- Master plan: one row per order/design/size/colour SKU
-- ---------------------------------------------------------------------------
create table if not exists public.fact_master (
    id              bigint generated always as identity primary key,
    upload_batch_id uuid references public.upload_batches (id) on delete cascade,
    order_no        text not null,
    order_key       text not null,
    design_no       text,
    design_key      text,
    buyer           text,
    product         text,
    size            text,
    colour          text,
    po_qty          numeric(14, 2) not null default 0,
    shipped_qty     numeric(14, 2) not null default 0,
    ex_factory      date,
    pp_meeting_date date,
    process_raw     text,
    processes       text[] not null default '{}',
    delivery_week   text,
    payload         jsonb not null default '{}'::jsonb,
    created_at      timestamptz not null default now()
);

create index if not exists idx_fact_master_order_key on public.fact_master (order_key);
create index if not exists idx_fact_master_buyer on public.fact_master (buyer);
create index if not exists idx_fact_master_ex_factory on public.fact_master (ex_factory);
create index if not exists idx_fact_master_processes on public.fact_master using gin (processes);

-- ---------------------------------------------------------------------------
-- Stage progress from the source status files
-- source: YARN | YD | YD_WVG | GREIGE | FDFP
-- ---------------------------------------------------------------------------
create table if not exists public.fact_process (
    id              bigint generated always as identity primary key,
    upload_batch_id uuid references public.upload_batches (id) on delete cascade,
    source          text not null
                    check (source in ('YARN', 'YD', 'YD_WVG', 'GREIGE', 'FDFP')),
    order_no        text,
    order_key       text,
    design_no       text,
    design_key      text,
    buyer           text,
    product         text,
    size            text,
    colour          text,
    process_name    text,
    order_qty       numeric(14, 2) not null default 0,
    received_qty    numeric(14, 2) not null default 0,
    issue_qty       numeric(14, 2) not null default 0,
    delivered_qty   numeric(14, 2) not null default 0,
    balance_qty     numeric(14, 2) not null default 0,
    commitment_date date,
    actual_date     date,
    status          text,
    payload         jsonb not null default '{}'::jsonb,
    created_at      timestamptz not null default now()
);

create index if not exists idx_fact_process_source on public.fact_process (source);
create index if not exists idx_fact_process_order_key on public.fact_process (order_key);
create index if not exists idx_fact_process_design_key on public.fact_process (design_key);
create index if not exists idx_fact_process_commitment on public.fact_process (commitment_date);

-- ---------------------------------------------------------------------------
-- TNA: revised commitments (replaces tna_workspace_store.sqlite3)
-- ---------------------------------------------------------------------------
create table if not exists public.tna_commitments (
    entity_key         text primary key,
    order_no           text not null default '',
    order_key          text not null default '',
    design_no          text not null default '',
    design_key         text not null default '',
    process            text not null default '',
    revised_commitment text not null,
    revised_date       date,
    feedback           text not null default '',
    updated_by_process text not null,
    updated_at         timestamptz not null default now()
);

create index if not exists idx_tna_commitments_order on public.tna_commitments (order_key);

-- ---------------------------------------------------------------------------
-- TNA: tasks raised between processes
-- ---------------------------------------------------------------------------
create table if not exists public.tna_tasks (
    task_id               uuid primary key default gen_random_uuid(),
    entity_key            text not null default '',
    order_no              text not null default '',
    order_key             text not null default '',
    design_no             text not null default '',
    design_key            text not null default '',
    buyer                 text not null default '',
    source_process        text not null default '',
    assigned_process      text not null,
    created_by_process    text not null default '',
    task_type             text not null default 'Follow up',
    title                 text not null,
    details               text not null default '',
    priority              text not null default 'Normal'
                          check (priority in ('Low', 'Normal', 'High', 'Critical')),
    due_at                timestamptz,
    status                text not null default 'Pending'
                          check (status in ('Pending', 'Completed')),
    created_at            timestamptz not null default now(),
    completed_at          timestamptz,
    completed_by_process  text,
    completion_notes      text not null default ''
);

create index if not exists idx_tna_tasks_assignee_status
    on public.tna_tasks (assigned_process, status, created_at desc);
create index if not exists idx_tna_tasks_order_design
    on public.tna_tasks (order_key, design_key);
create index if not exists idx_tna_tasks_due
    on public.tna_tasks (due_at) where status = 'Pending';

-- ---------------------------------------------------------------------------
-- TNA: immutable audit trail
-- ---------------------------------------------------------------------------
create table if not exists public.tna_history (
    event_id      bigint generated always as identity primary key,
    entity_key    text not null default '',
    order_no      text not null default '',
    order_key     text not null default '',
    design_no     text not null default '',
    design_key    text not null default '',
    process       text not null default '',
    event_type    text not null,
    actor_process text not null default '',
    target_process text not null default '',
    details       text not null default '',
    old_value     text not null default '',
    new_value     text not null default '',
    task_id       uuid,
    created_at    timestamptz not null default now()
);

create index if not exists idx_tna_history_order_design
    on public.tna_history (order_key, design_key, created_at desc);
create index if not exists idx_tna_history_entity
    on public.tna_history (entity_key, created_at desc);

-- ---------------------------------------------------------------------------
-- Reporting views
-- ---------------------------------------------------------------------------
create or replace view public.v_order_progress as
with master as (
    select
        m.order_key,
        min(m.order_no)                as order_no,
        min(m.buyer)                   as buyer,
        count(*)                       as sku_rows,
        count(distinct m.design_key)   as designs,
        sum(m.po_qty)                  as po_qty,
        sum(m.shipped_qty)             as shipped_qty,
        min(m.ex_factory)              as ex_factory,
        max(m.delivery_week)           as delivery_week
    from public.fact_master m
    group by m.order_key
),
stage as (
    select
        p.order_key,
        sum(p.order_qty)      as stage_order_qty,
        sum(p.delivered_qty)  as delivered_qty,
        sum(p.balance_qty)    as balance_qty
    from public.fact_process p
    group by p.order_key
)
select
    m.*,
    coalesce(s.stage_order_qty, 0) as stage_order_qty,
    coalesce(s.delivered_qty, 0)   as delivered_qty,
    coalesce(s.balance_qty, 0)     as balance_qty,
    case
        when coalesce(s.stage_order_qty, 0) > 0
            then least(round(100 * coalesce(s.delivered_qty, 0) / s.stage_order_qty, 1), 100)
        else 0
    end as completion_pct
from master m
left join stage s on s.order_key = m.order_key;

create or replace view public.v_stage_summary as
select
    p.source,
    count(*)                                                     as rows,
    count(distinct p.order_key)                                  as orders,
    coalesce(sum(p.order_qty), 0)                                as ordered_qty,
    coalesce(sum(p.delivered_qty), 0)                            as delivered_qty,
    coalesce(sum(p.balance_qty), 0)                              as balance_qty,
    case
        when coalesce(sum(p.order_qty), 0) > 0
            then least(round(100 * sum(p.delivered_qty) / sum(p.order_qty), 1), 100)
        else 0
    end                                                          as completion_pct
from public.fact_process p
group by p.source;

create or replace view public.v_tna_open_tasks as
select
    t.*,
    case when t.due_at is not null and t.due_at < now()
         then greatest(0, floor(extract(epoch from (now() - t.due_at)) / 86400))::int
         else 0
    end as days_overdue
from public.tna_tasks t
where t.status = 'Pending';

-- ---------------------------------------------------------------------------
-- Row-level security
-- Backend uses the service_role key, which bypasses RLS.
-- Direct anon/authenticated access is read-only.
-- ---------------------------------------------------------------------------
alter table public.upload_batches  enable row level security;
alter table public.fact_master     enable row level security;
alter table public.fact_process    enable row level security;
alter table public.tna_commitments enable row level security;
alter table public.tna_tasks       enable row level security;
alter table public.tna_history     enable row level security;

drop policy if exists "read upload batches" on public.upload_batches;
create policy "read upload batches" on public.upload_batches
    for select to anon, authenticated using (true);

drop policy if exists "read master" on public.fact_master;
create policy "read master" on public.fact_master
    for select to anon, authenticated using (true);

drop policy if exists "read process" on public.fact_process;
create policy "read process" on public.fact_process
    for select to anon, authenticated using (true);

drop policy if exists "read commitments" on public.tna_commitments;
create policy "read commitments" on public.tna_commitments
    for select to anon, authenticated using (true);

drop policy if exists "read tasks" on public.tna_tasks;
create policy "read tasks" on public.tna_tasks
    for select to anon, authenticated using (true);

drop policy if exists "read history" on public.tna_history;
create policy "read history" on public.tna_history
    for select to anon, authenticated using (true);

-- Writes are intentionally not granted to anon. The FastAPI backend performs
-- them with the service key. If you later add Supabase Auth, add policies like:
--   create policy "write tasks" on public.tna_tasks
--       for all to authenticated using (true) with check (true);

-- ---------------------------------------------------------------------------
-- Buyer contacts + shareable portal links
-- ---------------------------------------------------------------------------
create table if not exists public.buyer_contacts (
    id            uuid primary key default gen_random_uuid(),
    buyer         text not null,
    contact_name  text not null default '',
    email         text not null,
    created_by    text not null default '',
    created_at    timestamptz not null default now(),
    person_type   text not null default 'client'
                  check (person_type in ('internal', 'client', 'merchandiser')),
    department    text not null default ''
);

create index if not exists idx_buyer_contacts_buyer on public.buyer_contacts (buyer);

-- Additive migration for deployments created before person_type existed.
alter table public.buyer_contacts
    add column if not exists person_type text not null default 'client'
        check (person_type in ('internal', 'client', 'merchandiser'));
alter table public.buyer_contacts
    add column if not exists department text not null default '';
do $$
begin
    if not exists (
        select 1 from pg_constraint
        where conname = 'buyer_contacts_person_type_check'
    ) then
        alter table public.buyer_contacts
            add constraint buyer_contacts_person_type_check
            check (person_type in ('internal', 'client', 'merchandiser'));
    end if;
end $$;

-- Re-import upserts contacts by (person_type, lower(email)).
create unique index if not exists idx_buyer_contacts_person_email
    on public.buyer_contacts (person_type, lower(email));

-- Internal staff profile: the role drives the menu and write access, so it
-- lives on the people row instead of a role the user can pick. Applies to
-- person_type = 'internal' only; a new sign-in starts as viewer.
alter table public.buyer_contacts
    add column if not exists role text not null default 'viewer';

-- The old role list had coordinator/merchandiser/buyer/client. Replace it:
-- 'coordinator' becomes 'admin', an unknown value becomes 'viewer'.
alter table public.buyer_contacts drop constraint if exists buyer_contacts_role_check;
update public.buyer_contacts set role = 'admin' where role = 'coordinator';
update public.buyer_contacts
set role = 'viewer'
where role not in (
    'admin', 'ppc_general_manager', 'ppc_senior_manager', 'management',
    'ppc_manager', 'ppc_executive', 'merchandiser', 'buyer', 'client', 'viewer'
);
alter table public.buyer_contacts
    add constraint buyer_contacts_role_check
    check (role in (
        'admin', 'ppc_general_manager', 'ppc_senior_manager', 'management',
        'ppc_manager', 'ppc_executive', 'merchandiser', 'buyer', 'client', 'viewer'
    ));

-- Fast lookup of the signed-in staff email -> profile.
create index if not exists idx_buyer_contacts_internal_email
    on public.buyer_contacts (lower(email))
    where person_type = 'internal';

-- Add each internal person once, then set the role on that row:
--   insert into public.buyer_contacts (buyer, contact_name, email, person_type, department, role)
--   values ('', 'Full Name', 'name@company.com', 'internal', 'PPC', 'viewer')
--   on conflict (person_type, lower(email)) do update
--   set contact_name = excluded.contact_name,
--       department   = excluded.department,
--       role         = excluded.role;
-- Roles: admin (every section plus the Staff & roles page), the PPC manager
-- and management levels, merchandiser, buyer/client and viewer (view only).
-- A row with role '' falls back to "viewer".

-- Maps a contact (internal/client/merchandiser) to the buyers it handles.
-- buyer_key = upper(normalize_text(buyer)).
create table if not exists public.contact_buyers (
    contact_id uuid not null references public.buyer_contacts(id) on delete cascade,
    buyer_key  text not null,
    primary key (contact_id, buyer_key)
);

create index if not exists idx_contact_buyers_buyer_key on public.contact_buyers (buyer_key);

create table if not exists public.share_links (
    token         uuid primary key default gen_random_uuid(),
    order_key     text not null,
    order_no      text not null default '',
    buyer         text not null default '',
    created_by    text not null default '',
    revoked       boolean not null default false,
    created_at    timestamptz not null default now(),
    expires_at    timestamptz
);

create index if not exists idx_share_links_order on public.share_links (order_key);

-- ---------------------------------------------------------------------------
-- Query / escalation workflow (buyer + internal queries)
-- status: Open -> Acknowledged -> Escalated -> Resolved -> Closed
-- ---------------------------------------------------------------------------
create table if not exists public.queries (
    query_id          uuid primary key default gen_random_uuid(),
    order_key         text not null default '',
    order_no          text not null default '',
    buyer             text not null default '',
    raised_by         text not null,
    raised_via        text not null default 'internal'
                      check (raised_via in ('internal', 'portal')),
    subject           text not null,
    details           text not null default '',
    severity          text not null default 'Normal'
                      check (severity in ('Low', 'Normal', 'High', 'Critical')),
    status            text not null default 'Open'
                      check (status in ('Open', 'Acknowledged', 'Escalated', 'Resolved', 'Closed')),
    assigned_to       text not null default '',
    escalation_level  integer not null default 0,
    created_at        timestamptz not null default now(),
    updated_at        timestamptz not null default now(),
    resolved_at       timestamptz,
    closed_at         timestamptz
);

create index if not exists idx_queries_status on public.queries (status, created_at desc);
create index if not exists idx_queries_order on public.queries (order_key);

create table if not exists public.query_events (
    event_id    bigint generated always as identity primary key,
    query_id    uuid not null,
    event_type  text not null,
    actor       text not null default '',
    old_value   text not null default '',
    new_value   text not null default '',
    details     text not null default '',
    created_at  timestamptz not null default now()
);

create index if not exists idx_query_events_query on public.query_events (query_id, created_at desc);

-- Outbound notification attempts (share links + query escalations).
create table if not exists public.notifications (
    id          uuid primary key default gen_random_uuid(),
    query_id    uuid,
    channel     text not null default 'email',
    recipient   text not null,
    subject     text not null default '',
    body        text not null default '',
    status      text not null default 'pending'
                check (status in ('pending', 'sent', 'failed', 'skipped')),
    error       text,
    created_at  timestamptz not null default now(),
    sent_at     timestamptz
);

create index if not exists idx_notifications_created on public.notifications (created_at desc);

alter table public.buyer_contacts enable row level security;
alter table public.share_links      enable row level security;
alter table public.queries          enable row level security;
alter table public.query_events     enable row level security;
alter table public.notifications    enable row level security;

-- PII / token-bearing tables: RLS enabled with NO anon or authenticated
-- policies on purpose. Reads and writes go through the backend only
-- (service role key bypasses RLS). The anon key ships in the browser
-- bundle, so any read policy here would expose emails, portal tokens
-- and order queries to anyone who extracts it.

drop policy if exists "read buyer contacts" on public.buyer_contacts;
drop policy if exists "read share links" on public.share_links;
drop policy if exists "read queries" on public.queries;
drop policy if exists "read query events" on public.query_events;
drop policy if exists "read notifications" on public.notifications;

-- ---------------------------------------------------------------------------
-- Factory line-by-line stitching / finishing / filling plan
-- (ingested from OVER ALL FACTORY PLAN.xlsb)
-- ---------------------------------------------------------------------------
create table if not exists public.fact_factory_plan (
    id                bigint generated always as identity primary key,
    upload_batch_id   uuid references public.upload_batches (id) on delete cascade,
    unit              text not null default '',
    line              text not null default '',
    plan_date         date,
    yd_status         text not null default '',
    fdfp_status       text not null default '',
    trims_status      text not null default '',
    buyer             text not null default '',
    order_no          text not null default '',
    order_key         text not null default '',
    design_no         text not null default '',
    design_key        text not null default '',
    product           text not null default '',
    size              text not null default '',
    colour            text not null default '',
    qty               numeric(14, 2) not null default 0,
    sam               numeric(10, 2) not null default 0,
    operators         numeric(10, 2) not null default 0,
    prod_per_operator numeric(10, 2) not null default 0,
    target_qty        numeric(14, 2) not null default 0,
    remarks           text not null default '',
    payload           jsonb not null default '{}'::jsonb,
    created_at        timestamptz not null default now()
);

create index if not exists idx_factory_plan_unit on public.fact_factory_plan (unit);
create index if not exists idx_factory_plan_order_key on public.fact_factory_plan (order_key);
create index if not exists idx_factory_plan_buyer on public.fact_factory_plan (buyer);
create index if not exists idx_factory_plan_date on public.fact_factory_plan (plan_date);

-- ---------------------------------------------------------------------------
-- Department Support Ticket System (with optional deadline + tagged officials)
-- ---------------------------------------------------------------------------
create table if not exists public.support_tickets (
    ticket_id         uuid primary key default gen_random_uuid(),
    ticket_code       text not null,
    from_department   text not null default 'PPC',
    to_department     text not null,
    department_email  text not null default '',
    order_no          text not null default '',
    order_key         text not null default '',
    buyer             text not null default '',
    subject           text not null,
    details           text not null default '',
    priority          text not null default 'Normal'
                      check (priority in ('Low', 'Normal', 'High', 'Urgent')),
    status            text not null default 'Open'
                      check (status in ('Open', 'In Progress', 'Escalated', 'Resolved', 'Closed')),
    has_deadline      boolean not null default false,
    deadline          date,
    tagged_officials  jsonb not null default '[]'::jsonb,
    created_by        text not null default '',
    assigned_to       text not null default '',
    created_at        timestamptz not null default now(),
    updated_at        timestamptz not null default now(),
    resolved_at       timestamptz,
    closed_at         timestamptz
);

create index if not exists idx_support_tickets_status on public.support_tickets (status, created_at desc);
create index if not exists idx_support_tickets_dept on public.support_tickets (to_department);
create index if not exists idx_support_tickets_deadline on public.support_tickets (deadline);

create table if not exists public.support_ticket_events (
    event_id    bigint generated always as identity primary key,
    ticket_id   uuid not null references public.support_tickets (ticket_id) on delete cascade,
    event_type  text not null,
    actor       text not null default '',
    old_value   text not null default '',
    new_value   text not null default '',
    details     text not null default '',
    created_at  timestamptz not null default now()
);

create index if not exists idx_support_ticket_events_ticket on public.support_ticket_events (ticket_id, created_at desc);

alter table public.support_tickets       enable row level security;
alter table public.support_ticket_events enable row level security;

-- Cloud drive connections (Google Drive / Dropbox / OneDrive).
-- Tokens are per Supabase user; the worker talks to these tables with the
-- service role key, so row level security stays on and grants nothing.
create table if not exists public.cloud_tokens (
    id            bigint generated always as identity primary key,
    user_id       text not null,
    provider      text not null,
    access_token  text not null,
    refresh_token text not null default '',
    expires_at    timestamptz,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now(),
    unique (user_id, provider)
);

create table if not exists public.cloud_sync (
    id              bigint generated always as identity primary key,
    user_id         text not null,
    provider        text not null,
    cloud_file_id   text not null,
    file_name       text not null default '',
    last_modified   text not null default '',
    last_ingested   timestamptz not null default now(),
    upload_batch_id uuid,
    unique (user_id, provider, cloud_file_id)
);

create index if not exists idx_cloud_sync_user on public.cloud_sync (user_id, provider);

alter table public.cloud_tokens enable row level security;
alter table public.cloud_sync   enable row level security;
