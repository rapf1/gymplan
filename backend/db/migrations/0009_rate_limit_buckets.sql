-- 0009_rate_limit_buckets.sql
-- Shared PostgreSQL-backed rate limit store for NFR-016 (60 req/min/user)
-- so multi-instance deployments share counters without requiring Redis.
-- Locked down from app_user and reviewer; accessed only via SECURITY DEFINER.
-- Idempotent: safe to re-run.

create table if not exists rate_limit_buckets (
  bucket_key text primary key,
  window_start timestamptz not null,
  hits int not null check (hits >= 0)
);

alter table rate_limit_buckets enable row level security;
alter table rate_limit_buckets force row level security;
revoke all on rate_limit_buckets from public, app_user, reviewer;

create or replace function check_rate_limit(
  p_key text,
  p_limit int,
  p_window_seconds int
) returns boolean
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  v_now timestamptz := now();
  v_hits int;
begin
  if p_key is null or btrim(p_key) = '' or p_limit <= 0 or p_window_seconds <= 0 then
    return false;
  end if;

  insert into rate_limit_buckets (bucket_key, window_start, hits)
  values (p_key, v_now, 1)
  on conflict (bucket_key) do update
    set window_start = case
      when rate_limit_buckets.window_start + make_interval(secs => p_window_seconds) <= v_now
        then v_now
      else rate_limit_buckets.window_start
    end,
    hits = case
      when rate_limit_buckets.window_start + make_interval(secs => p_window_seconds) <= v_now
        then 1
      else rate_limit_buckets.hits + 1
    end
  returning hits into v_hits;

  return v_hits <= p_limit;
end;
$$;

revoke all on function check_rate_limit(text, int, int) from public;
grant execute on function check_rate_limit(text, int, int) to app_user;
