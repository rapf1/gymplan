-- 0005_m4_diet_and_timestamps.sql
-- Closes the M4 schema debts noted in 0001_init.sql:
--   1. profiles.diet_pattern CHECK ('bebas', 'vegetarian', 'vegan')
--   2. nutrition_targets.created_at timestamptz not null default now()
--   3. meal_plans.created_at timestamptz not null default now()
-- Idempotent: safe to re-run.

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'profiles_diet_pattern_check'
  ) then
    alter table profiles
      add constraint profiles_diet_pattern_check
      check (diet_pattern in ('bebas', 'vegetarian', 'vegan'));
  end if;
end $$;

alter table nutrition_targets
  add column if not exists created_at timestamptz not null default now();

alter table meal_plans
  add column if not exists created_at timestamptz not null default now();
