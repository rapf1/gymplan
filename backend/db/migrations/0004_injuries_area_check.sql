-- 0004_injuries_area_check.sql
-- Closes the T-031 schema debt noted in 0001_init.sql: enforce the 8 PRD B
-- injury areas at the database layer so invalid areas cannot sneak in via SQL
-- or future endpoints. Idempotent: safe to re-run.

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'injuries_area_check'
  ) then
    alter table injuries
      add constraint injuries_area_check check (
        area in (
          'bahu',
          'siku',
          'pergelangan tangan',
          'punggung bawah',
          'pinggul',
          'lutut',
          'pergelangan kaki',
          'leher'
        )
      );
  end if;
end $$;
