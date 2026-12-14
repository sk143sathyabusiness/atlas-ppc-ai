-- Staff roles for the signed-in top-right menu, and the admin page.
-- Safe to run more than once. Paste this into the Supabase SQL editor
-- (Database > SQL editor), then press Run. Run the whole script at one time.
--
-- An older database has no person_type column, so this script adds every
-- column it needs first.

-- 1. Add the columns when they are missing.
alter table public.buyer_contacts
    add column if not exists person_type text not null default 'client';
alter table public.buyer_contacts
    add column if not exists department text not null default '';
alter table public.buyer_contacts
    add column if not exists role text not null default 'viewer';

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

-- 2. Replace the old role list (it had coordinator/merchandiser/buyer/client).
--    The old value 'coordinator' becomes 'admin'. Any other unknown value
--    becomes 'viewer', so the new check constraint can be added.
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

-- New rows are view only until an admin sets the role.
alter table public.buyer_contacts alter column role set default 'viewer';

create index if not exists idx_buyer_contacts_internal_email
    on public.buyer_contacts (lower(email))
    where person_type = 'internal';

-- The client portal and the Contacts page also need this table. It was
-- missing in the live database together with the three columns above.
create table if not exists public.contact_buyers (
    contact_id uuid not null references public.buyer_contacts(id) on delete cascade,
    buyer_key  text not null,
    primary key (contact_id, buyer_key)
);

create index if not exists idx_contact_buyers_buyer_key
    on public.contact_buyers (buyer_key);

-- 3. Look at the columns that this table has now.
select column_name, data_type, is_nullable
from information_schema.columns
where table_schema = 'public' and table_name = 'buyer_contacts'
order by ordinal_position;

-- 4. Look at the internal people and their roles.
select id, contact_name, email, department, role
from public.buyer_contacts
where person_type = 'internal'
order by email;

-- 5. Make the first admin. Run this once, then use the app page
--    Staff & roles (left menu > Administration) for everybody else.
--    The email must match the Supabase sign-in email.
update public.buyer_contacts
set person_type  = 'internal',
    contact_name = 'Full Name',
    department   = 'PPC',
    role         = 'admin'
where lower(email) = lower('name@company.com');

-- 6. Add a person that has no row yet. Run this only when step 5 changed
--    0 rows, and change the values first.
insert into public.buyer_contacts
    (buyer, contact_name, email, person_type, department, role)
select '', 'Full Name', 'name@company.com', 'internal', 'PPC', 'admin'
where not exists (
    select 1 from public.buyer_contacts
    where lower(email) = lower('name@company.com')
);

-- 7. Make the table fill itself. A user that you add in Authentication
--    (or that signs up) gets a viewer row at once, so it shows in
--    Table Editor and on the Staff & roles page.
create or replace function public.staff_row_for_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.buyer_contacts
        (buyer, contact_name, email, person_type, department, role)
    select '',
           initcap(replace(split_part(lower(new.email), '@', 1), '.', ' ')),
           lower(new.email), 'internal', '', 'viewer'
    where coalesce(new.email, '') <> ''
      and not exists (
          select 1 from public.buyer_contacts
          where lower(email) = lower(new.email)
      );
    return new;
end;
$$;

drop trigger if exists on_auth_user_created_staff_row on auth.users;
create trigger on_auth_user_created_staff_row
    after insert on auth.users
    for each row execute function public.staff_row_for_new_user();

-- Roles and what each one opens in the left menu:
--   admin               every section, plus Administration > Staff & roles
--   ppc_general_manager every section, no admin page
--   ppc_senior_manager  every section, no admin page
--   management          Workflow, Execution, TNA, Data & people (view only)
--   ppc_manager         every section, no admin page
--   ppc_executive       Workflow, Execution, Production stages, TNA
--   merchandiser        Workflow, Execution, Production stages, TNA, Data
--   buyer, client       Workflow, Execution, TNA (view only)
--   viewer              Workflow, Execution, TNA (view only)
-- A person with role '' also reads as viewer.
