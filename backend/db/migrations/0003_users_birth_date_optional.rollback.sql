-- 0003_users_birth_date_optional.rollback.sql
--
-- Restore the PRD I3 shape (birth_date NOT NULL).
--
-- The NOT NULL constraint cannot be applied while any row still has a null
-- birth date. Those rows belong to users who consented but never passed the age
-- check. Deleting them would cascade to `consents` and destroy the record that
-- the user was asked -- the legal evidence PDP-001 requires -- so this rollback
-- refuses instead of destroying it. An operator who really wants the old
-- constraint must decide explicitly what to do with those consent records.

do $$
declare
  orphans int;
begin
  select count(*) into orphans from users where birth_date is null;
  if orphans > 0 then
    raise exception
      'Tidak bisa rollback 0003: % baris users tanpa birth_date (persetujuan tanpa cek usia). '
      'Putuskan dulu apa yang harus terjadi pada catatan persetujuan itu; '
      'menghapusnya akan membuang bukti PDP-001.', orphans
      using errcode = 'restrict_violation';
  end if;
end $$;

alter table users alter column birth_date set not null;
