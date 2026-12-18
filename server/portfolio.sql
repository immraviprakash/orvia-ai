-- Run only through portfolio_migrate.py inside its guarded transaction.
-- stage: Record installation and restricted role identities
create table if not exists installation (version int primary key check(version=1));
insert into installation(version) values(1) on conflict do nothing;
alter table installation add column if not exists role_ids jsonb;
update installation set role_ids=jsonb_build_array(
 'orvia_workspace'::regrole::oid::bigint, 'orvia_records'::regrole::oid::bigint
) where role_ids is null;

-- stage: Create profile and equipment tables

create table if not exists accounts (
 owner text primary key check(owner in ('E101','E102')), name text not null
);
create table if not exists balances (
 owner text references accounts, yr int, kind text, granted int, taken int,
 eligible boolean, primary key(owner, yr, kind)
);
create table if not exists equipment (
 asset text primary key, owner text references accounts, model text, kind text, warranty date
);
-- stage: Create policy vector table
create table if not exists chunks (
 id text primary key, meta jsonb not null, body text not null,
 digest text not null, embedding public.vector(384) not null
);

-- stage: Create visitor tables and ticket relationships
-- Only the trusted services set the transaction-local visitor from the session.
create table if not exists turns (
 id bigint generated always as identity primary key,
 visitor text not null default nullif(current_setting('orvia.visitor',true),''),
 owner text not null references accounts, thread text not null, request text not null,
 digest text not null, answer jsonb not null, recorded timestamptz not null default now(),
 unique(visitor,owner,thread,request)
);
create table if not exists tickets (
 id bigint generated always as identity primary key,
 visitor text not null default nullif(current_setting('orvia.visitor',true),''),
 owner text not null references accounts, action uuid unique not null,
 category text not null, summary text not null, status text not null default 'Open',
 created_at timestamptz not null default now(), unique(visitor,id)
);
create index if not exists tickets_by_visitor on tickets(visitor,owner,id desc);
create table if not exists ticket_cancellations (
 visitor text not null default nullif(current_setting('orvia.visitor',true),''),
 ticket_id bigint primary key, action uuid unique not null,
 cancelled_at timestamptz not null default now(),
 foreign key(visitor,ticket_id) references tickets(visitor,id) on delete cascade
);
-- stage: Apply visitor row-level security
do $$
declare item text;
begin
 foreach item in array array['turns','tickets','ticket_cancellations'] loop
   execute format('alter table %I enable row level security', item);
   if not exists (select from pg_policies where schemaname='orvia_portfolio'
                  and tablename=item and policyname='visitor_only') then
     execute format('create policy visitor_only on %I using
       (visitor = nullif(current_setting(''orvia.visitor'',true),''''))', item);
   end if;
 end loop;
end $$;

-- stage: Create provider budget function
-- Fixed-size counters survive process restarts. Only attempted calls consume budget.
create table if not exists usage (
 service text primary key check(service in ('gemini','groq')), day date not null, calls int not null
);
create or replace function reserve_call(provider text, ceiling_count int)
returns boolean language sql security definer set search_path=pg_catalog,orvia_portfolio,pg_temp as $$
 with allowed as (
   insert into usage as u
   select provider, (now() at time zone 'UTC')::date, 1 where ceiling_count > 0
   on conflict(service) do update set day=excluded.day,
      calls=case when u.day=excluded.day then u.calls+1 else 1 end
   where u.day<>excluded.day or u.calls < ceiling_count
   returning 1
 ) select exists(select from allowed)
$$;
-- stage: Create expiry function
-- Invoked on visitor arrival, never by a timer or a health probe.
create or replace function expire_visits() returns void
language sql security definer set search_path=pg_catalog,orvia_portfolio,pg_temp as $$
 delete from turns where recorded < now()-interval '1 hour';
 delete from tickets where created_at < now()-interval '1 hour';
$$;

-- stage: Apply least-privilege grants
revoke all on function reserve_call(text,int), expire_visits() from public;
grant execute on function reserve_call(text,int), expire_visits() to orvia_workspace;
grant usage on schema orvia_portfolio to orvia_workspace,orvia_records;
grant select on accounts,chunks to orvia_workspace;
grant select,insert on turns to orvia_workspace;
grant select(owner) on accounts to orvia_records;
grant select on balances,equipment to orvia_records;
grant select,insert on tickets,ticket_cancellations to orvia_records;
grant update(status) on tickets to orvia_records;
