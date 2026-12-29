-- 0001_init.sql — GymPlan schema (PRD I3).
--
-- Derived verbatim from backend/db/schema.sql, which remains the PRD reference
-- document. This migration is the source of truth that actually runs.
-- Idempotent: safe to re-run.
--
-- T-003 deliberately does NOT add these (tracked as debt in progress.txt):
--   profiles.diet_pattern CHECK ......... T-042
--   injuries.area CHECK (8 PRD B areas) .. T-031
--   nutrition_targets.created_at ........ T-024
--   meal_plans.created_at ............... T-042
--   id defaults (gen_random_uuid()) ...... API task

create table if not exists users (
  id uuid primary key,
  birth_date date not null,
  role text not null default 'user' check (role in ('user','reviewer','admin')),
  created_at timestamptz not null default now()
);
create table if not exists consents (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  purpose text not null check (purpose in ('service','research','llm','cross_border')),
  doc_version text not null,
  granted_at timestamptz not null,
  withdrawn_at timestamptz
);
create table if not exists screenings (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  answers jsonb not null,
  training_status text not null check (training_status in ('aktif','ditahan','nonaktif')),
  nutrition_status text not null check (nutrition_status in ('target','tanpa_target','tersembunyi')),
  created_at timestamptz not null default now()
);
create table if not exists clearances (
  id uuid primary key,
  screening_id uuid not null references screenings(id) on delete cascade,
  cleared_on date not null,
  expires_on date not null
);
create table if not exists profiles (
  user_id uuid primary key references users(id) on delete cascade,
  sex_bmr text check (sex_bmr in ('pria','wanita')),
  height_cm int check (height_cm between 130 and 220),
  onboarding_weight_kg numeric(4,1) check (onboarding_weight_kg between 35 and 250),
  work_activity text not null check (work_activity in ('duduk','berdiri','fisik')),
  recently_active boolean not null,
  experience_months int not null check (experience_months between 0 and 600),
  goal text not null check (goal in ('naik_otot','turun_lemak','kekuatan')),
  training_days smallint[] not null check (cardinality(training_days) between 2 and 6),
  session_minutes int not null check (session_minutes in (30,45,60,75,90)),
  equipment text[] not null,
  allergies text[] not null default '{}',
  diet_pattern text not null default 'bebas',
  food_budget_idr int check (food_budget_idr between 15000 and 500000),
  load_steps jsonb not null default '{}',
  updated_at timestamptz not null default now()
);
create table if not exists injuries (
  user_id uuid not null references users(id) on delete cascade,
  area text not null,
  status text not null check (status in ('nyeri','riwayat')),
  updated_at timestamptz not null default now(),
  primary key (user_id, area)
);
create table if not exists rule_versions (
  version text primary key,
  params jsonb not null,
  released_at timestamptz not null
);
create table if not exists exercises (
  id text primary key,
  name_id text not null,
  instructions_id text not null,
  pattern text not null,
  primary_muscle text not null,
  secondary_muscles text[] not null default '{}',
  equipment text not null,
  level text not null check (level in ('pemula','menengah')),
  excluded_areas text[] not null default '{}',
  media_url text,
  media_license text,
  source text not null,
  reviewed_by uuid references users(id),
  reviewed_at timestamptz,
  check (media_url is null or media_license is not null)
);
create table if not exists plans (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  rule_version text not null references rule_versions(version),
  status text not null check (status in ('aktif','arsip')),
  warnings jsonb not null default '[]',
  created_at timestamptz not null default now()
);
create unique index if not exists one_active_plan on plans(user_id) where status = 'aktif';
create table if not exists plan_sessions (
  id uuid primary key,
  plan_id uuid not null references plans(id) on delete cascade,
  queue_order int not null,
  template text not null,
  deload boolean not null default false,
  unique (plan_id, queue_order)
);
create table if not exists plan_items (
  id uuid primary key,
  plan_session_id uuid not null references plan_sessions(id) on delete cascade,
  position int not null,
  exercise_id text not null references exercises(id),
  sets int not null check (sets between 1 and 6),
  rep_low int not null,
  rep_high int not null,
  rir_min int not null,
  rest_seconds int not null,
  load_kg numeric(5,1)
);
create table if not exists workout_sessions (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  plan_session_id uuid references plan_sessions(id) on delete set null,
  client_id uuid not null,
  performed_at timestamptz not null,
  stop_reason text,
  unique (user_id, client_id)
);
create table if not exists workout_logs (
  id uuid primary key,
  workout_session_id uuid not null references workout_sessions(id) on delete cascade,
  client_id uuid not null,
  exercise_id text not null references exercises(id),
  set_no int not null,
  load_kg numeric(5,1) not null check (load_kg between 0 and 500),
  reps int not null check (reps between 1 and 100),
  rir int not null check (rir between 0 and 10),
  unique (workout_session_id, client_id)
);
create table if not exists body_metrics (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  measured_on date not null,
  weight_kg numeric(4,1) not null check (weight_kg between 35 and 250),
  unique (user_id, measured_on)
);
create table if not exists nutrition_targets (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  rule_version text not null references rule_versions(version),
  inputs jsonb not null,
  kcal int not null,
  protein_g int not null,
  fat_g int not null,
  carb_g int not null,
  fiber_g int not null,
  water_ml int not null,
  -- SAFE-008: +200 kkal may exceed the cumulative +/-300 bound.
  -- Deliberately no upper bound; do NOT add "check (correction_kcal <= 300)".
  correction_kcal int not null default 0 check (correction_kcal >= -300),
  valid_from date not null
);
create table if not exists adherence_reports (
  user_id uuid not null references users(id) on delete cascade,
  day date not null,
  followed_target boolean not null,
  primary key (user_id, day)
);
create table if not exists foods (
  id text primary key,
  name_id text not null,
  role text not null check (role in ('pokok','lauk','sayur','camilan')),
  portion_g numeric(6,1) not null,
  portion_label text not null,
  kcal numeric(6,1) not null,
  protein_g numeric(5,1) not null,
  fat_g numeric(5,1) not null,
  carb_g numeric(5,1) not null,
  allergens text[],
  diet_tags text[] not null default '{}',
  source text not null,
  license_note text not null
);
create table if not exists food_prices (
  food_id text not null references foods(id),
  city text not null,
  price_idr int not null check (price_idr > 0),
  surveyed_on date not null,
  primary key (food_id, city, surveyed_on)
);
create table if not exists meal_plans (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  target_id uuid not null references nutrition_targets(id) on delete cascade,
  day date not null,
  total_idr int not null,
  shortfall_idr int not null default 0
);
create table if not exists meal_plan_items (
  meal_plan_id uuid not null references meal_plans(id) on delete cascade,
  meal_no int not null,
  food_id text not null references foods(id),
  portions numeric(3,1) not null,
  primary key (meal_plan_id, meal_no, food_id)
);
create table if not exists research_enrollments (
  user_id uuid primary key references users(id) on delete cascade,
  study_code text not null unique,
  arm text not null check (arm in ('adaptif','statis')),
  stratum text not null,
  enrolled_at timestamptz not null,
  withdrawn_at timestamptz
);
create table if not exists adverse_events (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  occurred_at timestamptz not null,
  severity text not null check (severity in ('ringan','sedang','serius')),
  related text not null check (related in ('ya','tidak','belum_dinilai')),
  note text not null
);
-- NFR-017: audit_log must never carry health data (no answers/weight/token).
create table if not exists audit_log (
  id bigint generated always as identity primary key,
  actor_id uuid,
  action text not null,
  object_type text not null,
  object_id text,
  at timestamptz not null default now()
);

-- Seed required by the plans.rule_version / nutrition_targets.rule_version
-- foreign keys (they fail without it). Params mirror the engine constants in
-- backend/app/engine/ and RULE_VERSION.
insert into rule_versions (version, params, released_at) values (
  '1.0.0',
  '{
    "bmr_male_offset": 5,
    "bmr_female_offset": -161,
    "bmr_weight_factor": 10,
    "bmr_height_factor": 6.25,
    "bmr_age_factor": 5,
    "pal": {"duduk_le2": 1.40, "duduk_gt2": 1.55, "aktif_le2": 1.55, "aktif_gt2": 1.75},
    "floor_kcal": {"pria": 1500, "wanita": 1200},
    "max_deficit_kcal": 500,
    "max_cumulative_correction": 300,
    "safe_008_bump_kcal": 200,
    "calorie_step_kcal": 10,
    "macro_step_g": 1,
    "fat_ratio": 0.25,
    "protein_g_per_kg": 1.6,
    "muscle_gain_factor": 1.10,
    "muscle_gain_bmi_ceiling": 27.5,
    "bmi_no_deficit": 18.5,
    "weight_avg_days": 7,
    "evaluation_days": 14,
    "capacity_window_minutes": 8,
    "capacity_set_seconds": 45
  }'::jsonb,
  '2026-12-29T00:00:00Z'::timestamptz
) on conflict (version) do nothing;
