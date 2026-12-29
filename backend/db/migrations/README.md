# Migrasi basis data

Dijalankan oleh `backend/db/migrate.py` (lihat `migrate()`, `rollback()`, `drop_all()`).

## Aturan

- Satu migrasi = satu file `NNNN_nama.sql` **dan** satu `NNNN_nama.rollback.sql`.
  Runner menolak jalan kalau ada migrasi tanpa skrip mundur (PRD I9).
- Urut naik saat `migrate()`, **terbalik (terbaru dulu) saat `rollback()`**.
  Ketergantungan antar-file harus menghormati urutan ini: `0002` boleh
  bergantung pada `0001`, tetapi tidak sebaliknya. Objek bersama (fungsi,
  tipe, role) sebaiknya dibuat setelah tabel yang membutuhkannya dan dihapus
  sebelum tabel itu hilang.
- Idempoten: pakai `if not exists` / `create or replace` / `drop ... if exists`
  supaya aman dijalankan ulang.
- `backend/db/schema.sql` adalah acuan PRD I3 dan **tidak** ikut diubah.
  `0001_init.sql` diturunkan darinya.

## Rollback yang sulit

- Role (`0002`): `REVOKE` dulu, baru `DROP ROLE`. Postgres menolak men-drop role
  yang masih memiliki privilege atau objek.
- Policy: drop policy sebelum drop fungsi yang dipanggilnya.
- `schema_migrations` sengaja **tidak** dihapus; itu catatan milik runner.

## Menguji

```sh
cd backend
python -m pytest tests/test_rls.py
```

Test membuat cluster PostgreSQL sementara milik user lewat `initdb`
(tidak menyentuh cluster sistem), lalu mematikannya dan menghapus direktori
datanya di blok `finally` walaupun ada test yang gagal.

## Penghapusan akun & pemulihan cadangan (`PDP-005`–`PDP-007`)

- Data aktif dihapus segera lewat `DELETE /v1/account` (target SLA ≤ 24 jam, `PDP-005`).
- Cadangan basis data harus kedaluwarsa dalam 7 hari (`PDP-006`).
- Sebelum membuka kembali aplikasi setelah *restore* cadangan (`PDP-007`), jalankan
  `app.domain.privacy.replay_deletions(conn)` menggunakan peran admin/service agar semua ID pada
  `deleted_account_tombstones` dihapus ulang. Tabel tersebut hanya menyimpan `user_id` dan
  `deleted_at` (tanpa data kesehatan) serta dikunci dari `app_user` dan `reviewer`.
