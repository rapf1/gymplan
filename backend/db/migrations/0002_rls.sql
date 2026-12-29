-- 0002_rls.sql — row level security, least privilege, policy indexes.
--
-- NFR-008: every table holding user data gets RLS, forced so even the table
--          owner cannot read around it.
-- NFR-015: the 'reviewer' role reads content catalogs only, never health data.
-- NFR-017: audit_log carries no health data and is append-only.
-- NFR-014: identity comes from app.user_id, which the API sets from the
--          VERIFIED JWT via SET LOCAL (transaction-scoped, pool-safe).
--
-- Idempotent: safe to re-run.

-- ------------------------------------------------------------------ helper
-- Wrapped in (select ...) at call sites so the planner evaluates it once,
-- not once per row.
create or replace function app_current_user() returns uuid
language sql stable
as $$ select nullif(current_setting('app.user_id', true), '')::uuid $$;

-- ------------------------------------------------------------------- roles
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'app_user') then
    create role app_user nologin nobypassrls;
  else
    -- Harden an existing role instead of trusting it: a hand-created
    -- app_user must not keep SUPERUSER/BYPASSRLS/LOGIN.
    alter role app_user nologin nobypassrls nosuperuser;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'reviewer') then
    create role reviewer nologin nobypassrls;
  else
    alter role reviewer nologin nobypassrls nosuperuser;
  end if;
end
$$;

-- PostgreSQL grants EXECUTE on new functions and USAGE/CREATE on the public
-- schema to PUBLIC by default. Take that away first.
revoke all on schema public from public;
revoke create on schema public from public;
grant usage on schema public to app_user, reviewer;

-- ------------------------------------------------------------------ grants
-- Catalogs: read-only content, never personal data.
grant select on exercises, foods, food_prices, rule_versions to app_user;
grant select on exercises, foods, food_prices, rule_versions to reviewer;

-- Health tables: app_user may read/write, and RLS decides which rows.
grant select, insert, update, delete on
  users, consents, screenings, clearances, profiles, injuries,
  plans, plan_sessions, plan_items, workout_sessions, workout_logs,
  body_metrics, nutrition_targets, adherence_reports, meal_plans,
  meal_plan_items, research_enrollments, adverse_events
  to app_user;

-- Audit trail: append + read own entries only (no update/delete anywhere).
grant select, insert on audit_log to app_user;

-- No sequence grants needed: audit_log uses a generated identity column, and
-- the insert privilege covers it.
grant usage on all sequences in schema public to app_user;

-- ------------------------------------------------ RLS: direct-owner tables
-- Each policy has both USING (rows you may see/touch) and WITH CHECK (rows you
-- may write). Without WITH CHECK, user A could INSERT a row tagged user_id = B.

do $$
declare
  t text;
  direct text[] := array[
    'consents','screenings','profiles','injuries','body_metrics',
    'adherence_reports','plans','nutrition_targets','meal_plans',
    'workout_sessions','research_enrollments','adverse_events'
  ];
begin
  foreach t in array direct loop
    execute format('alter table %I enable row level security', t);
    execute format('alter table %I force row level security', t);
    execute format('drop policy if exists %I on %I', t || '_owner', t);
    execute format(
      'create policy %I on %I for all to app_user '
      'using (user_id = (select app_current_user())) '
      'with check (user_id = (select app_current_user()))',
      t || '_owner', t
    );
  end loop;
end
$$;

-- users: the primary key IS the identity.
alter table users enable row level security;
alter table users force row level security;
drop policy if exists users_self on users;
create policy users_self on users for all to app_user
  using (id = (select app_current_user()))
  with check (id = (select app_current_user()));

-- ------------------------------------------------ RLS: inherited ownership
-- Child tables have no user_id; ownership follows the parent chain. plan_items
-- and workout_logs need a two-hop join.

alter table clearances enable row level security;
alter table clearances force row level security;
drop policy if exists clearances_owner on clearances;
create policy clearances_owner on clearances for all to app_user
  using (exists (
    select 1 from screenings s
    where s.id = clearances.screening_id
      and s.user_id = (select app_current_user())
  ))
  with check (exists (
    select 1 from screenings s
    where s.id = clearances.screening_id
      and s.user_id = (select app_current_user())
  ));

alter table plan_sessions enable row level security;
alter table plan_sessions force row level security;
drop policy if exists plan_sessions_owner on plan_sessions;
create policy plan_sessions_owner on plan_sessions for all to app_user
  using (exists (
    select 1 from plans p
    where p.id = plan_sessions.plan_id
      and p.user_id = (select app_current_user())
  ))
  with check (exists (
    select 1 from plans p
    where p.id = plan_sessions.plan_id
      and p.user_id = (select app_current_user())
  ));

alter table plan_items enable row level security;
alter table plan_items force row level security;
drop policy if exists plan_items_owner on plan_items;
create policy plan_items_owner on plan_items for all to app_user
  using (exists (
    select 1 from plan_sessions ps
    join plans p on p.id = ps.plan_id
    where ps.id = plan_items.plan_session_id
      and p.user_id = (select app_current_user())
  ))
  with check (exists (
    select 1 from plan_sessions ps
    join plans p on p.id = ps.plan_id
    where ps.id = plan_items.plan_session_id
      and p.user_id = (select app_current_user())
  ));

alter table workout_logs enable row level security;
alter table workout_logs force row level security;
drop policy if exists workout_logs_owner on workout_logs;
create policy workout_logs_owner on workout_logs for all to app_user
  using (exists (
    select 1 from workout_sessions w
    where w.id = workout_logs.workout_session_id
      and w.user_id = (select app_current_user())
  ))
  with check (exists (
    select 1 from workout_sessions w
    where w.id = workout_logs.workout_session_id
      and w.user_id = (select app_current_user())
  ));

alter table meal_plan_items enable row level security;
alter table meal_plan_items force row level security;
drop policy if exists meal_plan_items_owner on meal_plan_items;
create policy meal_plan_items_owner on meal_plan_items for all to app_user
  using (exists (
    select 1 from meal_plans m
    where m.id = meal_plan_items.meal_plan_id
      and m.user_id = (select app_current_user())
  ))
  with check (exists (
    select 1 from meal_plans m
    where m.id = meal_plan_items.meal_plan_id
      and m.user_id = (select app_current_user())
  ));

-- ----------------------------------------------------------- RLS: audit_log
-- Append-only. A caller may only record actions attributed to itself, and may
-- only read its own entries; rows with a NULL actor (system/migration events)
-- are invisible to app_user.
alter table audit_log enable row level security;
alter table audit_log force row level security;
drop policy if exists audit_log_read_own on audit_log;
create policy audit_log_read_own on audit_log for select to app_user
  using (actor_id = (select app_current_user()) and actor_id is not null);
drop policy if exists audit_log_append_own on audit_log;
create policy audit_log_append_own on audit_log for insert to app_user
  with check (actor_id = (select app_current_user()) and actor_id is not null);

-- The reviewer role gets no policy anywhere on user data: RLS denies by
-- default, and it was granted no privileges on those tables either.

-- --------------------------------------------------------------- indexes
-- One index per column used inside a policy predicate. plan_items and
-- workout_logs also need the lookup column indexed or every policy check
-- becomes a sequential scan.
create index if not exists consents_user_id_idx on consents (user_id);
create index if not exists screenings_user_id_idx on screenings (user_id);
create index if not exists clearances_screening_id_idx on clearances (screening_id);
create index if not exists injuries_user_id_idx on injuries (user_id);
create index if not exists body_metrics_user_id_idx on body_metrics (user_id);
create index if not exists adherence_reports_user_id_idx on adherence_reports (user_id);
create index if not exists plans_user_id_idx on plans (user_id);
create index if not exists plan_sessions_plan_id_idx on plan_sessions (plan_id);
create index if not exists plan_items_plan_session_id_idx on plan_items (plan_session_id);
create index if not exists workout_sessions_user_id_idx on workout_sessions (user_id);
create index if not exists workout_logs_workout_session_id_idx on workout_logs (workout_session_id);
create index if not exists nutrition_targets_user_id_idx on nutrition_targets (user_id);
create index if not exists meal_plans_user_id_idx on meal_plans (user_id);
create index if not exists meal_plans_target_id_idx on meal_plans (target_id);
create index if not exists meal_plan_items_meal_plan_id_idx on meal_plan_items (meal_plan_id);
create index if not exists research_enrollments_user_id_idx on research_enrollments (user_id);
create index if not exists adverse_events_user_id_idx on adverse_events (user_id);
create index if not exists audit_log_actor_id_idx on audit_log (actor_id);
