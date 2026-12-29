-- 0004_injuries_area_check.rollback.sql
-- Removes the CHECK constraint added by 0004_injuries_area_check.sql.
-- Safe to re-run.

alter table injuries drop constraint if exists injuries_area_check;
