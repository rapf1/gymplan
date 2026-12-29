-- 0001_init.rollback.sql — undo 0001_init.sql.
-- Drops in reverse dependency order. NFR-008 policies die with their tables
-- (but 0002_* must be rolled back first; the runner does newest-first).

drop table if exists audit_log cascade;
drop table if exists adverse_events cascade;
drop table if exists research_enrollments cascade;
drop table if exists meal_plan_items cascade;
drop table if exists meal_plans cascade;
drop table if exists food_prices cascade;
drop table if exists foods cascade;
drop table if exists adherence_reports cascade;
drop table if exists nutrition_targets cascade;
drop table if exists body_metrics cascade;
drop table if exists workout_logs cascade;
drop table if exists workout_sessions cascade;
drop table if exists plan_items cascade;
drop table if exists plan_sessions cascade;
drop index if exists one_active_plan;
drop table if exists plans cascade;
drop table if exists exercises cascade;
drop table if exists rule_versions cascade;
drop table if exists injuries cascade;
drop table if exists profiles cascade;
drop table if exists clearances cascade;
drop table if exists screenings cascade;
drop table if exists consents cascade;
drop table if exists users cascade;
