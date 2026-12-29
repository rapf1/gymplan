-- 0009_rate_limit_buckets.rollback.sql
-- Reverse 0009_rate_limit_buckets.sql.

revoke all on function check_rate_limit(text, int, int) from app_user;
drop function if exists check_rate_limit(text, int, int);
drop table if exists rate_limit_buckets;
