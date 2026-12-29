-- 0006_m5_privacy_tables.sql
-- M5 privacy & PDP compliance tables (FR-013, PDP-005..007, PDP-014):
--   1. deleted_account_tombstones: minimal ID-only list (NO health data) used to
--      reject revoked tokens immediately and replay deletions after backup restore.
--   2. objections: records user objections to automated processing (PP 33/2026).
-- Idempotent: safe to re-run.

create table if not exists deleted_account_tombstones (
  user_id uuid primary key,
  deleted_at timestamptz not null default now()
);

alter table deleted_account_tombstones enable row level security;
alter table deleted_account_tombstones force row level security;
revoke all on deleted_account_tombstones from public, app_user, reviewer;

-- SECURITY DEFINER helpers keep app_user blind to other users' deleted IDs.
create or replace function is_account_deleted(p_user_id uuid) returns boolean
language sql stable security definer set search_path = public, pg_temp
as $$
  select exists (
    select 1 from deleted_account_tombstones where user_id = p_user_id
  );
$$;

revoke all on function is_account_deleted(uuid) from public;
grant execute on function is_account_deleted(uuid) to app_user;

create or replace function record_account_deletion(p_user_id uuid) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  if p_user_id is null or p_user_id <> app_current_user() then
    raise exception 'tidak boleh menghapus akun pengguna lain';
  end if;
  insert into deleted_account_tombstones (user_id, deleted_at)
  values (p_user_id, now())
  on conflict (user_id) do nothing;
end;
$$;

revoke all on function record_account_deletion(uuid) from public;
grant execute on function record_account_deletion(uuid) to app_user;

-- PDP-014: objections to automated processing and requests for human review.
create table if not exists objections (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  subject text not null,
  reason text not null,
  status text not null default 'diterima' check (status in ('diterima', 'ditinjau', 'selesai')),
  created_at timestamptz not null default now()
);

grant select, insert on objections to app_user;
alter table objections enable row level security;
alter table objections force row level security;
drop policy if exists objections_owner on objections;
create policy objections_owner on objections for all to app_user
  using (user_id = (select app_current_user()))
  with check (user_id = (select app_current_user()));
create index if not exists objections_user_id_idx on objections (user_id);
