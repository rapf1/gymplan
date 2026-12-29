# TASKS

Status tiap task ada di `features.json`, bukan di sini. Kerjain berurutan, satu task per sesi.

Command `pytest` dan `ruff` dijalanin dari `backend/`, `npm` dari `frontend/`. File test yang belum ada dibikin sebagai bagian dari task-nya.

## M0. Pondasi

### T-001 Pastikan engine acuan jalan
- Selesai kalau: pytest dan ruff lulus di mesin ini
- Cek: `python -m pytest -q && ruff check .`
- Di luar scope: nambah fitur

### T-002 Scaffold frontend PWA (React, TypeScript, Vite)
- Selesai kalau: npm run lint, test, dan build lulus; command ditambah ke CLAUDE.md
- Cek: `npm run lint && npm test && npm run build`
- Di luar scope: layar fitur

### T-003 Migrasi database dan row level security (NFR-008)
- Selesai kalau: schema.sql jalan di Postgres kosong; user A nggak bisa baca data user B
- Cek: `python -m pytest tests/test_rls.py`
- Di luar scope: data contoh produksi

### T-004 CI buat test dan lint
- Selesai kalau: pipeline gagal kalau satu test gagal
- Cek: `dorong branch percobaan dengan test gagal`
- Di luar scope: deploy otomatis

## M1. Masuk, persetujuan, skrining

### T-010 Login email OTP dan Google (NFR-012, NFR-013, NFR-014)
- Selesai kalau: endpoint tanpa token balas 401; ID user diambil dari token
- Cek: `python -m pytest tests/test_auth.py`
- Di luar scope: login password

### T-011 Persetujuan terpisah (FR-001, PDP-001 sampai PDP-004)
- Selesai kalau: TC-001 lulus
- Cek: `python -m pytest tests/test_consent.py`
- Di luar scope: persetujuan LLM

### T-012 Cek usia tanpa simpan data kalau ditolak (SAFE-001)
- Selesai kalau: usia 18 dan 61 ditolak, database tetap kosong
- Cek: `python -m pytest tests/test_age.py`
- Di luar scope: program untuk anak

### T-013 Skrining Q1–Q10 dan status akses (FR-002, SAFE-002)
- Selesai kalau: UT-08 sampai UT-12 dan TC-002 lulus
- Cek: `python -m pytest tests/test_screening.py`
- Di luar scope: mengubah isi pertanyaan

### T-014 Izin tenaga kesehatan dan skrining ulang (SAFE-003, SAFE-004)
- Selesai kalau: izin kedaluwarsa 12 bulan; status gizi nggak berubah
- Cek: `python -m pytest tests/test_clearance.py`
- Di luar scope: upload surat dokter

### T-015 Onboarding dan profil (PRD bagian B)
- Selesai kalau: tiap field di luar rentang ditolak dengan nama field
- Cek: `python -m pytest tests/test_profile.py`
- Di luar scope: impor dari aplikasi lain

## M2. Rule engine produksi

### T-020 Target gizi dan penjelasannya (FR-007, FR-201 sampai FR-206)
- Selesai kalau: UT-01 sampai UT-07 dan TC-007 lulus; serat dan air ikut tabel AKG
- Cek: `python -m pytest tests/`
- Di luar scope: menu makanan

### T-021 Penyusun rencana latihan (FR-003, FR-101 sampai FR-105)
- Selesai kalau: UT-21, UT-23, UT-24 dan TC-003 lulus
- Cek: `python -m pytest tests/`
- Di luar scope: UI rencana

### T-022 Progresi, kalibrasi, pembulatan beban (FR-106 sampai FR-111, SAFE-009, SAFE-010)
- Selesai kalau: UT-17 sampai UT-19 dan UT-22 lulus; kenaikan kedua dalam seminggu ditolak
- Cek: `python -m pytest tests/`
- Di luar scope: prediksi ML

### T-023 Deload, antrean, jeda, kepatuhan (FR-112, FR-114 sampai FR-116, SAFE-013)
- Selesai kalau: UT-20 lulus; ada test tiap ambang jeda
- Cek: `python -m pytest tests/`
- Di luar scope: notifikasi

### T-024 Koreksi dua mingguan (FR-011, FR-207, SAFE-007, SAFE-008)
- Selesai kalau: UT-13 sampai UT-16 dan TC-011 lulus
- Cek: `python -m pytest tests/`
- Di luar scope: koreksi harian

## M3. Latihan sehari-hari

### T-030 Katalog gerakan yang sudah diperiksa (FR-004)
- Selesai kalau: gerakan tanpa reviewed_at nggak muncul (TC-004)
- Cek: `python -m pytest tests/test_catalog.py`
- Di luar scope: gambar free-exercise-db

### T-031 Ganti gerakan dan filter cedera (FR-005, FR-113)
- Selesai kalau: TC-005 lulus; maksimal 5 pengganti
- Cek: `python -m pytest tests/test_substitute.py`
- Di luar scope: embedding

### T-032 Lapor gejala dan nyeri (SAFE-011, SAFE-012, SAFE-015)
- Selesai kalau: gejala menghentikan sesi dan nampilin 112 atau 119, juga saat luring
- Cek: `npm test -- symptoms`
- Di luar scope: telepon otomatis

### T-033 Catat set dan sinkron (FR-006, FR-117, NFR-002, NFR-003)
- Selesai kalau: TC-006 lulus; set tetap ada setelah app dibuka ulang luring
- Cek: `python -m pytest tests/test_sync.py && npm test -- offline`
- Di luar scope: edit log dari server

### T-034 Atur ulang rencana (FR-010)
- Selesai kalau: TC-010 lulus
- Cek: `python -m pytest tests/test_reorganize.py`
- Di luar scope: kalender eksternal

## M4. Berat dan makan

### T-040 Log berat dan konfirmasi nilai janggal (FR-009, FR-215)
- Selesai kalau: TC-009 dan TC-015 lulus
- Cek: `python -m pytest tests/test_body.py`
- Di luar scope: timbangan pintar

### T-041 Data makanan, porsi, alergen, harga (FR-208 sampai FR-210)
- Selesai kalau: impor menolak baris tanpa sumber atau license_note
- Cek: `python -m pytest tests/test_foods.py`
- Di luar scope: data TKPI sebelum izin terbit

### T-042 Menu sesuai target dan anggaran (FR-008, FR-211 sampai FR-214)
- Selesai kalau: TC-008 lulus di 1.000 menu
- Cek: `python -m pytest tests/test_menu.py`
- Di luar scope: optimasi linear

## M5. Transparansi dan hak pengguna

### T-050 Layar Kenapa segini (FR-012)
- Selesai kalau: TC-012 lulus
- Cek: `npm test -- explain`
- Di luar scope: chat

### T-051 Hapus akun (FR-013, PDP-005 sampai PDP-007)
- Selesai kalau: TC-013 lulus
- Cek: `python -m pytest tests/test_delete.py`
- Di luar scope: hapus cadangan manual

### T-052 Ekspor data dan keberatan (FR-014, PDP-013, PDP-014)
- Selesai kalau: TC-014 lulus; keberatan tercatat
- Cek: `python -m pytest tests/test_export.py`
- Di luar scope: ekspor PDF

## M6. Siap uji

### T-060 Uji sifat keselamatan dan akses silang (PRD I8)
- Selesai kalau: 10.000 profil acak lolos; semua akses silang ditolak
- Cek: `python -m pytest -q`
- Di luar scope: penetration test berbayar

### T-061 Aksesibilitas dan performa (NFR-001, NFR-005 sampai NFR-007, NFR-010, NFR-011)
- Selesai kalau: nggak ada pelanggaran; p95 pembuatan rencana ≤ 2 detik
- Cek: `npm test -- a11y`
- Di luar scope: redesign

### T-062 Fitur riset: kelompok acak dan kejadian merugikan (PRD L, ETH-001 sampai ETH-005)
- Selesai kalau: arm statis mematikan FR-207 dan kenaikan volume; SAFE tetap aktif
- Cek: `python -m pytest tests/test_research.py`
- Di luar scope: analisis statistik

## Jangan dikerjain dulu

- P1: FR-015 (grafik), FR-016 (optimasi menu), FR-216 (label IMT).
- P2: FR-017 (ML), FR-018 (LLM).

## Kerjaan manusia, bukan Claude

- Cari pelatih, ahli gizi, dan dokter buat tinjau skrining, cedera, dan angka (sebelum T-013 dipakai orang).
- Ajukan etik ke komite penelitian kalau mau publikasi.
- Minta izin Tabel Komposisi Pangan Indonesia (sebelum T-041 diisi data asli).
- Bikin ilustrasi atau foto gerakan sendiri.
- Survei harga makanan di satu kota.
- Tinjauan hukum UU PDP dan PP 33/2026.
