-- 0008_hardening_and_fixes.sql
-- Retroactive M4-M6 review fixes:
--   1. Tighten is_account_deleted() so app_user can only check its own JWT id
--      (closes the arbitrary UUID existence oracle on deleted_account_tombstones).
--   2. Add atomic per-stratum counter for deterministic 1:1 stratified block
--      randomization (PRD L3) without exposing other participants under RLS.
-- Idempotent: safe to re-run.

create or replace function is_account_deleted(p_user_id uuid) returns boolean
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  if p_user_id is null or p_user_id <> app_current_user() then
    raise exception 'tidak boleh memeriksa status penghapusan pengguna lain';
  end if;
  return exists (
    select 1 from deleted_account_tombstones where user_id = p_user_id
  );
end;
$$;

revoke all on function is_account_deleted(uuid) from public;
grant execute on function is_account_deleted(uuid) to app_user;

create table if not exists research_stratum_counters (
  stratum text primary key,
  next_pos int not null default 0 check (next_pos >= 0)
);

alter table research_stratum_counters enable row level security;
alter table research_stratum_counters force row level security;
revoke all on research_stratum_counters from public, app_user, reviewer;

create or replace function next_research_position(p_stratum text) returns int
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  assigned_pos int;
begin
  if p_stratum is null or btrim(p_stratum) = '' then
    raise exception 'stratum wajib diisi';
  end if;
  insert into research_stratum_counters (stratum, next_pos)
  values (p_stratum, 1)
  on conflict (stratum) do update
    set next_pos = research_stratum_counters.next_pos + 1
  returning next_pos - 1 into assigned_pos;
  return assigned_pos;
end;
$$;

revoke all on function next_research_position(text) from public;
grant execute on function next_research_position(text) to app_user;
