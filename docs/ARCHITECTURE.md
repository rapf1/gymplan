# Arsitektur GymPlan

Disalin dari PRD bagian I. Kalau berubah, ubah keduanya.

## I1. Keputusan tumpukan [ASUMSI]

| Lapisan | Pilihan | Alasan |
|---|---|---|
| Klien | PWA: React, TypeScript, service worker, IndexedDB | Satu basis kode, bisa luring |
| API | FastAPI (Python) | Rule engine dan ML satu bahasa |
| Basis data dan auth | PostgreSQL dan Auth dari Supabase, region Singapura | Dikelola, cocok untuk 1 developer |
| Rule engine | modul Python murni tanpa akses jaringan atau jam sistem | Deterministik dan mudah diuji |

v0.1 menyebut Flutter sebagai pilihan lain; v1.0 memilih PWA. Rule engine hanya ada di server, sedangkan klien menyimpan hasilnya. Data diproses di luar Indonesia, sehingga bagian J4 di PRD.md wajib dipenuhi.

## I2. Arsitektur

```mermaid
flowchart LR
  U[Pengguna] --> PWA[PWA React]
  PWA --> IDB[(IndexedDB)]
  PWA -->|HTTPS dan JWT| API[API FastAPI]
  PWA -->|login| AUTH[Supabase Auth]
  API --> ENG[Rule engine]
  API --> DB[(PostgreSQL)]
  API -.P2.-> LLM[Penyedia LLM]
  DB -.P2.-> ML[Batch ML]
  ADM[Peninjau konten] --> API
```

## I3. Skema basis data

```sql
create table users (
  id uuid primary key,
  birth_date date not null,
  role text not null default 'user' check (role in ('user','reviewer','admin')),
  created_at timestamptz not null default now()
);
create table consents (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  purpose text not null check (purpose in ('service','research','llm','cross_border')),
  doc_version text not null,
  granted_at timestamptz not null,
  withdrawn_at timestamptz
);
create table screenings (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  answers jsonb not null,
  training_status text not null check (training_status in ('aktif','ditahan','nonaktif')),
  nutrition_status text not null check (nutrition_status in ('target','tanpa_target','tersembunyi')),
  created_at timestamptz not null default now()
);
create table clearances (
  id uuid primary key,
  screening_id uuid not null references screenings(id) on delete cascade,
  cleared_on date not null,
  expires_on date not null
);
create table profiles (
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
create table injuries (
  user_id uuid not null references users(id) on delete cascade,
  area text not null,
  status text not null check (status in ('nyeri','riwayat')),
  updated_at timestamptz not null default now(),
  primary key (user_id, area)
);
create table rule_versions (
  version text primary key,
  params jsonb not null,
  released_at timestamptz not null
);
create table exercises (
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
create table plans (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  rule_version text not null references rule_versions(version),
  status text not null check (status in ('aktif','arsip')),
  warnings jsonb not null default '[]',
  created_at timestamptz not null default now()
);
create unique index one_active_plan on plans(user_id) where status = 'aktif';
create table plan_sessions (
  id uuid primary key,
  plan_id uuid not null references plans(id) on delete cascade,
  queue_order int not null,
  template text not null,
  deload boolean not null default false,
  unique (plan_id, queue_order)
);
create table plan_items (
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
create table workout_sessions (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  plan_session_id uuid references plan_sessions(id) on delete set null,
  client_id uuid not null,
  performed_at timestamptz not null,
  stop_reason text,
  unique (user_id, client_id)
);
create table workout_logs (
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
create table body_metrics (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  measured_on date not null,
  weight_kg numeric(4,1) not null check (weight_kg between 35 and 250),
  unique (user_id, measured_on)
);
create table nutrition_targets (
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
  correction_kcal int not null default 0 check (correction_kcal >= -300),
  valid_from date not null
);
create table adherence_reports (
  user_id uuid not null references users(id) on delete cascade,
  day date not null,
  followed_target boolean not null,
  primary key (user_id, day)
);
create table foods (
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
create table food_prices (
  food_id text not null references foods(id),
  city text not null,
  price_idr int not null check (price_idr > 0),
  surveyed_on date not null,
  primary key (food_id, city, surveyed_on)
);
create table meal_plans (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  target_id uuid not null references nutrition_targets(id) on delete cascade,
  day date not null,
  total_idr int not null,
  shortfall_idr int not null default 0
);
create table meal_plan_items (
  meal_plan_id uuid not null references meal_plans(id) on delete cascade,
  meal_no int not null,
  food_id text not null references foods(id),
  portions numeric(3,1) not null,
  primary key (meal_plan_id, meal_no, food_id)
);
create table research_enrollments (
  user_id uuid primary key references users(id) on delete cascade,
  study_code text not null unique,
  arm text not null check (arm in ('adaptif','statis')),
  stratum text not null,
  enrolled_at timestamptz not null,
  withdrawn_at timestamptz
);
create table adverse_events (
  id uuid primary key,
  user_id uuid not null references users(id) on delete cascade,
  occurred_at timestamptz not null,
  severity text not null check (severity in ('ringan','sedang','serius')),
  related text not null check (related in ('ya','tidak','belum_dinilai')),
  note text not null
);
create table audit_log (
  id bigint generated always as identity primary key,
  actor_id uuid,
  action text not null,
  object_type text not null,
  object_id text,
  at timestamptz not null default now()
);
```

Status `allergens` bernilai NULL berarti "tidak diketahui", sedangkan daftar kosong berarti sudah diperiksa dan tidak ada. Arm statis mematikan FR-207 dan kenaikan volume FR-103 (lihat L). `audit_log` tidak menyimpan data kesehatan.

### I3a. Row level security dan identitas koneksi (NFR-008, NFR-014, NFR-015)

Migrasi berversi ada di `backend/db/migrations/` (`0001_init`, `0002_rls`,
`0003_users_birth_date_optional`, `0004_injuries_area_check`, `0005_m4_diet_and_timestamps`,
`0006_m5_privacy_tables`, `0007_symptoms_idempotency`, `0008_hardening_and_fixes`),
masing-masing dengan pasangan `.rollback.sql`. `backend/db/schema.sql`
tetap acuan PRD I3 dan tidak diubah.

Tambahan migrasi pasca-I3:
- `0003`: `users.birth_date` menjadi nullable agar persetujuan (`FR-001`) bisa tercatat sebelum cek usia (`SAFE-001`). `age_gate` tetap menolak `birth_date IS NULL` maupun usia di luar `19–60` (`PRD F7`).
- `0004`: constraint `CHECK` 8 area cedera (`PRD B`) pada tabel `injuries`.
- `0005`: constraint `CHECK` `profiles.diet_pattern` (`bebas`, `vegetarian`, `vegan`) dan kolom `created_at` pada `nutrition_targets` & `meal_plans`.
- `0006`: tabel `deleted_account_tombstones` (ID saja, tanpa data kesehatan, `PDP-007`) dengan fungsi `SECURITY DEFINER` serta tabel `objections` ber-RLS (`PDP-014`).
- `0007`: tabel `symptom_reports` ber-RLS untuk idempotensi `POST /v1/symptoms` berbasis `(user_id, client_id)` (ikut diekspor oleh `GET /v1/export`).
- `0008`: memperketat `is_account_deleted()` agar hanya bisa memeriksa `app_current_user()` (menutup *existence oracle*), serta tabel `research_stratum_counters` terkunci + fungsi `next_research_position()` untuk blok acak berstrata 1:1 atomik (`PRD L3`).
- `0009`: tabel `rate_limit_buckets` terkunci + fungsi `SECURITY DEFINER check_rate_limit()` untuk store rate limit bersama berbasis PostgreSQL (`PostgresRateLimitStore`, `NFR-016`) tanpa ketergantungan Redis eksternal.

Rate limit (`NFR-016`): `backend/app/rate_limit.py` menyediakan antarmuka `RateLimitStore`, implementasi default `InMemoryRateLimitStore` (*thread-safe*, single-instance), dan `PostgresRateLimitStore` (shared multi-instance tanpa Redis). Injeksikan via `create_app(..., rate_limit_store=...)`.

Endpoint operasional tambahan di luar tabel `I4` (`API-01`–`API-21`):
- `GET /v1/consents`, `POST /v1/consents/{id}/withdraw` (`PDP-013`)
- `GET /v1/screenings/current`, `GET /v1/profile`, `GET /v1/body-metrics`, `GET /v1/foods`
- `GET/POST /v1/objections` (`PDP-014`)
- `POST /v1/research/enroll`, `POST /v1/research/withdraw`, `POST /v1/research/adverse-events` (`PRD L`, `ETH-002`–`ETH-005`)
- `POST /v1/planning/*` dan `POST /v1/progression/*` (endpoint bantu domain)

**Kontrak wajib untuk API.** Setiap transaksi **wajib** menetapkan identitas dari JWT terverifikasi sebelum menyentuh tabel:

```sql
begin;
select set_config('app.user_id', :sub_from_verified_jwt, true);  -- true = SET LOCAL
-- ... query ...
commit;
```

- `true` membuat nilainya **hanya berlaku selama transaksi**. Saat `commit`/`rollback`, nilainya hilang, sehingga koneksi aman dipakai ulang oleh connection pool. Jangan pernah pakai `set` biasa (`is_local = false`), karena identitas akan bocor ke permintaan berikutnya di koneksi yang sama.
- Sumber nilai **hanya** token yang sudah diverifikasi (`NFR-014`). Jangan pernah mengambil `user_id` dari body, query param, atau header buatan klien.
- Tanpa identitas, policy mengevaluasi NULL sehingga **nol baris** terlihat (fail-closed), bukan semua baris.

**Peran basis data.** `app_user` dan `reviewer` dibuat `NOLOGIN NOBYPASSRLS` dan tidak diberi privilege ke `PUBLIC`. API tersambung memakai akun login miliknya lalu `SET ROLE app_user`; RLS tetap berlaku karena `force row level security` aktif, termasuk untuk pemilik tabel. `reviewer` hanya punya `SELECT` pada katalog konten (`exercises`, `foods`, `food_prices`, `rule_versions`) dan **tidak** punya privilege apa pun pada tabel berisi data kesehatan (`NFR-015`).

Tabel anak tanpa `user_id` (`clearances`, `plan_sessions`, `plan_items`, `workout_logs`, `meal_plan_items`) dijaga lewat `EXISTS` ke rantai induknya; `plan_items` dan `workout_logs` butuh dua lompatan. `audit_log` hanya menerima `SELECT` dan `INSERT` (append-only), dan `WITH CHECK` memaksa `actor_id` sama dengan pemanggil sehingga entri tidak bisa dipalsukan.

## I4. Kontrak API

Semua endpoint berawalan `/v1`, memakai JSON, dan memerlukan header `Authorization: Bearer <JWT>` kecuali `/health`.

| ID | Metode dan path | Fungsi | Masukan | Keluaran | FR |
|---|---|---|---|---|---|
| API-01 | POST /consents | catat persetujuan | purpose, doc_version | consent | FR-001 |
| API-02 | POST /age-check | cek usia, tanpa menyimpan jika ditolak | birth_date | eligible | SAFE-001 |
| API-03 | POST /screenings | skrining | answers Q1–Q10 | training_status, nutrition_status | FR-002 |
| API-04 | POST /clearances | catat izin | screening_id, cleared_on | status baru | SAFE-003 |
| API-05 | PUT /profile | simpan profil dan cedera | field Bagian B | profil | FR-002, FR-003 |
| API-06 | POST /plans | buat rencana | kosong | rencana | FR-003 |
| API-07 | GET /plans/current | rencana aktif | tidak ada | rencana | FR-003 |
| API-08 | GET /exercises | katalog | muscle, equipment, level | daftar | FR-004 |
| API-09 | GET /plan-items/{id}/substitutes | pengganti | tidak ada | maksimal 5 | FR-005 |
| API-10 | PATCH /plan-items/{id} | terapkan pengganti | exercise_id | item | FR-005 |
| API-11 | POST /logs/sync | sinkron log | sessions dengan client_id | accepted, duplicates, errors | FR-006 |
| API-12 | GET /nutrition/target | target aktif dan penjelasannya | tidak ada | target, explain | FR-007, FR-012 |
| API-13 | POST /menus | buat menu | day, city | menu | FR-008 |
| API-14 | POST /body-metrics | timbang | measured_on, weight_kg, confirmed | metric | FR-009, FR-215 |
| API-15 | POST /plans/reorganize | atur ulang | training_days opsional | rencana baru | FR-010 |
| API-16 | POST /adherence | patuh target hari ini | day, followed_target | tersimpan | FR-011 |
| API-17 | POST /corrections/evaluate | evaluasi koreksi (juga dijadwalkan) | tidak ada | correction, reason | FR-011 |
| API-18 | DELETE /account | hapus akun | konfirmasi | 202 | FR-013 |
| API-19 | GET /export | ekspor | tidak ada | JSON | FR-014 |
| API-20 | POST /symptoms | lapor gejala atau nyeri | type, area, score | status baru | SAFE-011, SAFE-012 |
| API-21 | GET /health | cek layanan | tidak ada | ok | operasional |

Contoh API-03:

```json
// permintaan
{ "answers": { "q1": "tidak", "q2": "tidak", "q3": "tidak", "q4": "ya", "q5": "tidak",
               "q6": "tidak", "q7": "tidak", "q8": "tidak", "q9": "tidak", "q10": "tidak" } }
// jawaban 201
{ "training_status": "ditahan", "nutrition_status": "target", "referral": "dokter" }
```

Contoh API-11:

```json
// permintaan
{ "sessions": [ { "client_id": "5f0c2a9e-2b7a-4c1e-9d55-0a1b2c3d4e5f",
  "plan_session_id": "b1d7c0a2-1111-4222-8333-944455556666",
  "performed_at": "2027-03-02T17:30:00+07:00",
  "sets": [ { "client_id": "9a8b7c6d-1234-4abc-9def-001122334455",
              "exercise_id": "squat_goblet", "set_no": 1,
              "load_kg": 20, "reps": 12, "rir": 2 } ] } ] }
// jawaban 200
{ "accepted": 1, "duplicates": 0, "errors": [] }
```

Contoh API-12:

```json
{ "target": { "kcal": 1790, "protein_g": 112, "fat_g": 50, "carb_g": 223,
              "fiber_g": 32, "water_ml": 2350 },
  "explain": [ { "item": "bmr", "formula": "10*70+6.25*160-5*27-161", "value": 1404,
                 "label": "PAPER", "sources": ["E-01", "E-02"],
                 "limitation": "Belum divalidasi pada orang Indonesia" } ],
  "rule_version": "1.0.0" }
```

## I5. Autentikasi dan keamanan

| ID | Persyaratan |
|---|---|
| NFR-012 | Login memakai kode sekali pakai lewat email atau akun Google. |
| NFR-013 | Access token berlaku maksimal 1 jam. |
| NFR-014 | API mengambil ID pengguna dari token, bukan dari isi permintaan. |
| NFR-015 | Peninjau konten tidak dapat membaca data kesehatan pengguna. |
| NFR-016 | API membatasi 60 permintaan per menit per pengguna. |
| NFR-017 | Log server tidak memuat jawaban skrining, berat, atau token. |

## I6. Mode luring

- Disimpan di perangkat: kerangka aplikasi, rencana minggu berjalan, instruksi gerakannya, target terakhir, dan antrean log.
- Setiap sesi dan set mendapat `client_id` UUID di perangkat, sehingga pengiriman ulang tidak menggandakan data.
- Rencana dari server menang; log hanya ditambahkan dan tidak ditimpa.
- Skrining, pembuatan rencana, dan perubahan target membutuhkan koneksi.
- SAFE-011 berjalan di perangkat tanpa koneksi, lalu statusnya disinkronkan.
- Keluar akun menghapus seluruh data lokal setelah antrean terkirim atau pengguna menyetujui pembuangannya.

## I7. Penanganan error

Format: `{"error": {"code": "...", "message": "...", "field": "..."}}`.

| HTTP | code | Kejadian | Perilaku klien |
|---|---|---|---|
| 400 | INVALID_FIELD | di luar rentang | tandai field |
| 401 | UNAUTHENTICATED | token habis | perbarui token, lalu login ulang jika gagal |
| 403 | STATUS_BLOCKED | status ditahan atau tersembunyi | tampilkan layar rujukan |
| 409 | CONFIRM_REQUIRED | FR-215 | tampilkan konfirmasi |
| 422 | NO_FEASIBLE_PLAN | tidak ada gerakan lolos filter | jelaskan filter penyebab |
| 429 | RATE_LIMITED | terlalu banyak permintaan | coba lagi setelah waktu yang diberikan |
| 500 | INTERNAL | gagal tak terduga | simpan antrean, tawarkan coba lagi |

## I8. Pengujian

| Jenis | Isi | Syarat lulus |
|---|---|---|
| Unit | UT-01 sampai UT-24 | semua lulus |
| Sifat (acak) | 10.000 profil acak di dalam rentang valid | SAFE-005, SAFE-006, SAFE-007 tidak pernah dilanggar dan karbohidrat ≥ 0 |
| Integrasi | TC di bawah | semua lulus |
| Keamanan | akses silang antar pengguna pada tiap endpoint | semua ditolak |
| Aksesibilitas | NFR-005 sampai NFR-007, NFR-010, NFR-011 | tanpa pelanggaran |
| Performa | 100 pengguna serentak | NFR-001 terpenuhi |
| Pemulihan | pulihkan cadangan ke lingkungan staging tiap bulan | data terbaca |

| ID | Kasus integrasi |
|---|---|
| TC-001 | Tolak persetujuan, pastikan tidak ada data kesehatan tersimpan |
| TC-002 | Q3 ya menghasilkan status ditahan dan API-06 menjawab 403 |
| TC-003 | Profil pemula 3 hari menghasilkan 3 sesi dalam kapasitas |
| TC-004 | Gerakan tanpa reviewed_at tidak muncul di API-08 |
| TC-005 | Bahu nyeri tidak menghasilkan pengganti terlarang |
| TC-006 | Kirim log yang sama dua kali, tersimpan sekali |
| TC-007 | Profil Dina menghasilkan angka UT-01 lewat API-12 |
| TC-008 | Alergi udang tidak pernah muncul pada 1.000 menu buatan |
| TC-009 | Status tersembunyi menolak API-14 |
| TC-010 | Jeda 20 hari menghasilkan beban 90% lewat API-15 |
| TC-011 | Data laju 0,1% menghasilkan koreksi −100 |
| TC-012 | Tiap target punya rumus, label, sumber, dan batasan |
| TC-013 | Setelah API-18, login gagal dan semua tabel pengguna kosong |
| TC-014 | Ekspor memuat profil, rencana, dan log pemilik saja |
| TC-015 | Berat berbeda lebih dari 5% menghasilkan 409 |

## I9. Deployment

Tiga lingkungan: dev, staging, produksi. Setiap perubahan menjalankan unit, integrasi, dan uji keamanan sebelum dipasang. Migrasi basis data berversi dan punya skrip mundur. Rilis aturan baru menaikkan `rule_version`, sedangkan rencana lama tetap menunjuk versinya.

## I10. Ketertelusuran fitur P0

| FR | Kriteria penerimaan | Data | API | Tes |
|---|---|---|---|---|
| FR-001 | A6 | consents | API-01 | TC-001 |
| FR-002 | A6 | screenings, profiles, injuries | API-03, API-05 | TC-002, UT-08 sampai UT-12 |
| FR-003 | A6 | plans, plan_sessions, plan_items | API-06, API-07 | TC-003, UT-21, UT-23, UT-24 |
| FR-004 | A6 | exercises | API-08 | TC-004 |
| FR-005 | A6 | exercises, plan_items | API-09, API-10 | TC-005 |
| FR-006 | A6 | workout_sessions, workout_logs | API-11 | TC-006, UT-17 sampai UT-19 |
| FR-007 | A6 | nutrition_targets | API-12 | TC-007, UT-01 sampai UT-07 |
| FR-008 | A6 | foods, food_prices, meal_plans, meal_plan_items | API-13 | TC-008 |
| FR-009 | A6 | body_metrics | API-14 | TC-009 |
| FR-010 | A6 | plans, plan_sessions | API-15 | TC-010, UT-20 |
| FR-011 | A6 | adherence_reports, body_metrics, nutrition_targets | API-16, API-17 | TC-011, UT-13 sampai UT-16 |
| FR-012 | A6 | nutrition_targets, rule_versions | API-12 | TC-012 |
| FR-013 | A6 | semua tabel pengguna | API-18 | TC-013 |
| FR-014 | A6 | semua tabel pengguna | API-19 | TC-014 |
| FR-215 | A6 | body_metrics | API-14 | TC-015 |

## I11. Estimasi biaya per bulan (uji coba sampai 100 pengguna)

| Pos | Perkiraan | Label |
|---|---|---|
| Supabase Pro | mulai US$25 | https://supabase.com/pricing |
| Hosting API | US$10–25 | [ASUMSI] |
| Domain (dibagi per bulan) | US$2 | [ASUMSI] |
| Email login | US$0 pada volume uji | [ASUMSI] |
| Total | US$37–52 | belum termasuk pajak, ilustrasi, honor peninjau, dan LLM |

Paket gratis Supabase tidak dipakai untuk produksi karena proyek dijeda setelah seminggu tidak aktif dan tanpa cadangan. Perkiraan volume [ASUMSI]: 1.000 pengguna × 16 sesi × 20 set = 320.000 baris log per bulan. Biaya LLM BELUM TERVERIFIKASI.
