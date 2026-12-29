# GymPlan
PWA perencana latihan beban dan makan untuk dewasa 19–60 tahun di Indonesia.

## Command (jalanin dari folder backend/)
- Install: pip install -e ".[dev]"
- Test: python -m pytest -q
- Test satu: python -m pytest tests/test_engine.py -k ut_01
- Lint: ruff check .
- Test DB/RLS: python -m pytest tests/test_rls.py  (bikin cluster Postgres sementara sendiri, tidak sentuh cluster sistem)

## Command frontend (jalanin dari folder frontend/)
- Install: npm install
- Lint: npm run lint
- Test: npm test
- Build: npm run build
- Dev: npm run dev

## Konvensi
- Semua angka kalori, makro, set, dan beban cuma boleh dihitung di backend/app/engine/.
  Frontend dan LLM nggak boleh ngitung ulang.
- Engine itu Python murni: tanpa jaringan, tanpa baca jam sistem.
- Pembulatan setengah ke atas (pakai round_half_up), jangan round() bawaan.
- Kode dan komentar boleh Inggris. Teks yang dilihat pengguna wajib bahasa Indonesia.
- Sebut ID requirement (FR-, SAFE-, NFR-) di nama test dan pesan commit.

## Jebakan
- Aturan SAFE-xxx menang atas target, preferensi, dan anggaran.
- Angka di test_engine.py berasal dari PRD. Kalau test gagal, benerin kodenya, bukan angkanya.
- Modul `backend/app/engine/` tetap Python murni; logika API/DB/penjadwalan berada di `app/domain/` dan `app/api/`.
- Gambar free-exercise-db nggak boleh dipakai (asalnya nggak jelas).
- Jangan log jawaban skrining, berat badan, atau token.
- Tabel berisi data pengguna wajib RLS + force; identitas dari `app.user_id` (SET LOCAL dari JWT), bukan dari body.
- alergen NULL = "tidak diketahui", daftar kosong = sudah dicek nggak ada.

## Dokumen (baca kalau relevan, jangan di-@)
- PRD.md: requirement (cari pakai ID, jangan baca semua)
- TASKS.md: daftar task dan kriteria selesai
- features.json: status tiap task
- progress.txt: catatan antar sesi
- docs/ARCHITECTURE.md: skema DB dan API
- docs/DESIGN.md: layar dan arahan UI

## Alur
- Satu task per sesi. Task sedang atau besar: tulis plan.md dulu, tunggu disetujui.
- Ubah "passes" di features.json cuma setelah command ceknya beneran lulus; tunjukin outputnya.
- Selesai task: update progress.txt, lalu commit.
