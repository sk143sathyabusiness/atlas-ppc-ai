-- Staff name + role for the signed-in top-right menu.
-- Safe to run more than once. Paste this into the Supabase SQL editor
-- (Database > SQL editor), then press Run.
--
-- An older database has no person_type column, so this script adds every
-- column it needs first. Run the whole script at one time.

-- 1. Add the columns when they are missing.
alter table public.buyer_contacts
    add column if not exists person_type text not null default 'client';
alter table public.buyer_contacts
    add column if not exists department text not null default '';
alter table public.buyer_contacts
    add column if not exists role text not null default '';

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
    if not exists (
        select 1 from pg_constraint
        where conname = 'buyer_contacts_role_check'
    ) then
        alter table public.buyer_contacts
            add constraint buyer_contacts_role_check
            check (role in ('', 'coordinator', 'merchandiser', 'buyer', 'client'));
    end if;
end $$;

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

-- 2. Look at the columns that this table has now.
select column_name, data_type, is_nullable
from information_schema.columns
where table_schema = 'public' and table_name = 'buyer_contacts'
order by ordinal_position;

-- 3. Look at the internal people and their roles.
select id, contact_name, email, department, role
from public.buyer_contacts
where person_type = 'internal'
order by email;

-- 4. Set the name, department and role of one person.
--    Change the email, the name, the department and the role, then Run.
--    The email must match the Supabase sign-in email.
--    person_type = 'internal' is what lets the app find this row.
update public.buyer_contacts
set person_type  = 'internal',
    contact_name = 'Full Name',
    department   = 'PPC',
    role         = 'merchandiser'
where lower(email) = lower('name@company.com');

-- 5. Add a person that has no row yet. Run this only when step 4 changed
--    0 rows, and change the values first.
insert into public.buyer_contacts
    (buyer, contact_name, email, person_type, department, role)
select '', 'Full Name', 'name@company.com', 'internal', 'PPC', 'merchandiser'
where not exists (
    select 1 from public.buyer_contacts
    where lower(email) = lower('name@company.com')
);

-- Roles: coordinator (full control), merchandiser (stages, TNA, data in),
-- buyer or client (view only). A row with role '' is treated as buyer.
