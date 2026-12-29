-- 0007_symptoms_idempotency.sql
-- Idempotent symptom/red-flag log storage keyed by (user_id, client_id) so
-- offline retries of POST /v1/symptoms never duplicate screening holds or
-- lose payload-mismatch detection.
-- Idempotent: safe to re-run.

create table if not exists symptom_reports (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  client_id uuid not null,
  type text not null check (
    type in ('nyeri_dada', 'pingsan', 'sesak_berat', 'jantung_berdebar', 'nyeri_sendi')
  ),
  area text check (
    area is null or area in (
      'bahu', 'siku', 'pergelangan tangan', 'punggung bawah',
      'pinggul', 'lutut', 'pergelangan kaki', 'leher'
    )
  ),
  score int check (score is null or score between 0 and 10),
  stop_session boolean not null,
  stop_exercise boolean not null,
  recorded boolean not null,
  training_status text not null check (training_status in ('aktif', 'ditahan', 'nonaktif')),
  marked_injury_area text,
  referral text,
  created_at timestamptz not null default now(),
  unique (user_id, client_id)
);

grant select, insert on symptom_reports to app_user;
alter table symptom_reports enable row level security;
alter table symptom_reports force row level security;
drop policy if exists symptom_reports_owner on symptom_reports;
create policy symptom_reports_owner on symptom_reports for all to app_user
  using (user_id = (select app_current_user()))
  with check (user_id = (select app_current_user()));
create index if not exists symptom_reports_user_id_idx on symptom_reports (user_id);
