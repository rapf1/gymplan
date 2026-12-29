# Draf Checklist & Formulir Tinjauan Manusia (BELUM DITANDATANGANI)

> **PERINGATAN PENTING:** Semua berkas di folder ini adalah **DRAF KERJA** untuk membantu tinjauan manusia nyata. Berkas ini **BUKAN** persetujuan hukum, komite etik, tenaga kesehatan, maupun izin data TKPI. Jangan mencentang atau mengklaim "lulus" sebelum ditandatangani oleh pihak berwenang yang sesungguhnya.

## 1. Tinjauan Ahli Klinis (`DEP-001`, PRD Lampiran 4)
- **Dokter / spesialis kedokteran olahraga:** `[ ] Belum ditinjau`
  - Skrining `Q1`–`Q10` (`PRD C1`), aturan tahan/nonaktif (`SAFE-002`, `SAFE-003`, `SAFE-004`).
  - Red flag darurat `112`/`119` (`SAFE-011`) dan penafian (`SAFE-015`).
- **Fisioterapis / pelatih bersertifikat:** `[ ] Belum ditinjau`
  - Katalog gerakan terperiksa (`reviewed_at`), pemetaan `excluded_areas` cedera 8 area (`FR-113`), aturan nyeri ≥4 (`SAFE-012`), progresi & deload (`FR-106`–`FR-112`, `SAFE-009`–`SAFE-010`).
  - Resolusi benturan `FR-111` (usaha ≤10) vs `PRD D2` dan `FR-112` (minggu 8) vs `PRD L3`.
- **Ahli gizi:** `[ ] Belum ditinjau`
  - Rumus BMR/TDEE/makro (`PRD E1`–`E3`), lantai kalori `1200`/`1500` (`SAFE-005`), defisit maks `500` (`SAFE-006`), stop defisit IMT `< 18,5` (`SAFE-007`), naik `+200` (`SAFE-008`), dan status tersembunyi `SAFE-014`.

## 2. Persetujuan Komite Etik (`DEP-002`, `ETH-001`)
- Nomor protokol / surat laik etik: `______________________` (Status: **BELUM ADA**)
- Lampiran wajib: formulir *informed consent* terpisah (`ETH-002`), mekanisme keluar studi tanpa penalti (`ETH-003`), skema pseudonimisasi `GP-...` (`ETH-004`), SOP pelaporan *adverse event* (`ETH-005`), protokol analisis pra-daftar (`ETH-006`).

## 3. Izin Tertulis Data Pangan TKPI (`DEP-003`)
- Instansi / pemilik data: Kementerian Kesehatan RI (Tabel Komposisi Pangan Indonesia).
- Nomor surat izin & lingkup lisensi: `______________________` (Status: **BELUM ADA**)
- Aturan teknis: `app/domain/foods.py::import_foods()` menolak setiap baris tanpa `source` dan `license_note`.

## 4. Aset Ilustrasi Gerakan Asli (`DEP-004`, `D-01`)
- Status: **BELUM ADA** (gambar dari `free-exercise-db` diblokir oleh `safe_media_url()`).
- Wajib mencantumkan pembuat, lisensi jelas, dan disimpan lokal atau URL `https://` tepercaya.

## 5. Tinjauan Hukum UU 27/2022 & PP 33/2026 (`DEP-005`, PRD Lampiran 5)
- Konsultan hukum: `______________________` (Status: **BELUM DITINJAU**)
- Poin tinjauan:
  - Dasar pemrosesan & pemberitahuan privasi (`PDP-001`–`PDP-004`).
  - Transfer data lintas batas ke Singapura (`cross_border` consent).
  - Hapus akun, kadaluwarsa cadangan 7 hari, tombstone `replay_deletions()` (`PDP-005`–`PDP-007`).
  - Hak keberatan pemrosesan otomatis (`PDP-014`) & prosedur pelaporan kebocoran 3×24 jam.
  - Evaluasi lisensi paket runtime: `psycopg`/`psycopg-binary` (`LGPL-3.0-only`) dan `cffi` (`MIT-0`, ditarik `cryptography` untuk `RS256`/`JWKS`).

## 6. Templat Survei Harga Pangan Lokal (`FR-210`)
Isi dari survei lapangan nyata sebelum diimpor:

| `food_id` | `city` | `price_idr` | `surveyed_on` (YYYY-MM-DD) | `source` | `license_note` |
|---|---|---|---|---|---|
| *(contoh)* | *(Jakarta)* | *(isi nyata)* | *(isi nyata)* | *(survei lapangan)* | *(milik internal)* |
