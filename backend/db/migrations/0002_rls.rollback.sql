-- 0002_rls.rollback.sql — undo 0002_rls.sql.
-- Order matters: REVOKE before DROP ROLE, and drop every policy before the
-- helper function it calls.

-- Revoke privileges first so the roles own nothing when they are dropped.
revoke all on all tables in schema public from app_user, reviewer;
revoke all on all sequences in schema public from app_user, reviewer;
revoke all on schema public from app_user, reviewer;
revoke all on function app_current_user() from public;

-- Policies.
drop policy if exists audit_log_append_own on audit_log;
drop policy if exists audit_log_read_own on audit_log;
drop policy if exists meal_plan_items_owner on meal_plan_items;
drop policy if exists workout_logs_owner on workout_logs;
drop policy if exists plan_items_owner on plan_items;
drop policy if exists plan_sessions_owner on plan_sessions;
drop policy if exists clearances_owner on clearances;
drop policy if exists users_self on users;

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
    execute format('drop policy if exists %I on %I', t || '_owner', t);
    execute format('alter table %I no force row level security', t);
  end loop;
end
$$;

-- Restore RLS to its pre-0002 (disabled) state.
alter table users no force row level security;
alter table users disable row level security;
alter table clearances no force row level security;
alter table clearances disable row level security;
alter table plan_sessions no force row level security;
alter table plan_sessions disable row level security;
alter table plan_items no force row level security;
alter table plan_items disable row level security;
alter table workout_logs no force row level security;
alter table workout_logs disable row level security;
alter table meal_plan_items no force row level security;
alter table meal_plan_items disable row level security;
alter table audit_log no force row level security;
alter table audit_log disable row level security;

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
    execute format('alter table %I disable row level security', t);
  end loop;
end
$$;

-- Indexes created by 0002.
drop index if exists audit_log_actor_id_idx;
drop index if exists adverse_events_user_id_idx;
drop index if exists research_enrollments_user_id_idx;
drop index if exists meal_plan_items_meal_plan_id_idx;
drop index if exists meal_plans_target_id_idx;
drop index if exists meal_plans_user_id_idx;
drop index if exists nutrition_targets_user_id_idx;
drop index if exists workout_logs_workout_session_id_idx;
drop index if exists workout_sessions_user_id_idx;
drop index if exists plan_items_plan_session_id_idx;
drop index if exists plan_sessions_plan_id_idx;
drop index if exists plans_user_id_idx;
drop index if exists adherence_reports_user_id_idx;
drop index if exists body_metrics_user_id_idx;
drop index if exists injuries_user_id_idx;
drop index if exists clearances_screening_id_idx;
drop index if exists screenings_user_id_idx;
drop index if exists consents_user_id_idx;

-- Helper then roles (roles must outlive every object referencing them).
drop function if exists app_current_user();
drop role if exists app_user;
drop role if exists reviewer;
