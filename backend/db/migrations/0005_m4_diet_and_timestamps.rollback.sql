-- 0005_m4_diet_and_timestamps.rollback.sql
-- Reverts 0005_m4_diet_and_timestamps.sql. Safe to re-run.

alter table meal_plans drop column if exists created_at;
alter table nutrition_targets drop column if exists created_at;
alter table profiles drop constraint if exists profiles_diet_pattern_check;
