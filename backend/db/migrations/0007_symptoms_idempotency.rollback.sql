-- 0007_symptoms_idempotency.rollback.sql
-- Reverse 0007_symptoms_idempotency.sql.

drop policy if exists symptom_reports_owner on symptom_reports;
drop index if exists symptom_reports_user_id_idx;
drop table if exists symptom_reports;
