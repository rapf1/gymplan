-- 0008_hardening_and_fixes.rollback.sql
-- Reverse 0008_hardening_and_fixes.sql.

revoke all on function next_research_position(text) from app_user;
drop function if exists next_research_position(text);
drop table if exists research_stratum_counters;

create or replace function is_account_deleted(p_user_id uuid) returns boolean
language sql stable security definer set search_path = public, pg_temp
as $$
  select exists (
    select 1 from deleted_account_tombstones where user_id = p_user_id
  );
$$;

revoke all on function is_account_deleted(uuid) from public;
grant execute on function is_account_deleted(uuid) to app_user;
