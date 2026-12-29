-- 0006_m5_privacy_tables.rollback.sql
-- Reverts 0006_m5_privacy_tables.sql.
-- Safe to re-run.

drop table if exists objections;
drop function if exists record_account_deletion(uuid);
drop function if exists is_account_deleted(uuid);
drop table if exists deleted_account_tombstones;
