---
name: verify-gymplan
description: Cara ngejalanin GymPlan dan nyoba ngerusaknya. Pakai sebelum menandai task lulus.
---
1. Di backend/: `python -m pytest -q` lalu `ruff check .`. Tempel outputnya.
2. Kalau frontend sudah ada, di frontend/: `npm run lint && npm test && npm run build`.
3. Coba rusak bagian yang baru diubah:
   - usia 18, 19, 60, 61
   - berat 35, 250, dan di luar rentang
   - IMT di bawah 18,5 milih turun lemak
   - jawab "tidak ingin menjawab" di skrining
   - kirim log yang sama dua kali
   - matikan internet pas nyimpen set
   - user A minta data user B
4. Laporkan yang gagal apa adanya. Jangan ubah angka di test biar lulus.
