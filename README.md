# GymPlan, kit awal Claude Code

## Cara mulai
1. Ekstrak zip, buka terminal di folder `gymplan/`.
2. `git init && git add -A && git commit -m "kit awal"`
3. `cd backend`, `python -m venv .venv`, aktifkan, lalu `pip install -e ".[dev]"`.
4. `python -m pytest -q` dan `ruff check .` harus lulus.
5. Balik ke `gymplan/`, jalanin `claude` (dari terminal yang venv-nya aktif).
6. Cek `/context` (CLAUDE.md kebaca) dan `/hooks` (Stop hook kedaftar).
7. Prompt pertama:

```
Baca progress.txt dan features.json. Kerjain T-001 aja sesuai TASKS.md.
Tunjukin output command ceknya sebelum ubah "passes".
```

Kalau perintah `python` nggak ada (sering di macOS/Linux), ganti jadi `python3` di
`.claude/settings.json`.

## Isi
| File | Fungsi |
|---|---|
| CLAUDE.md | instruksi inti |
| PRD.md | apa yang dibikin |
| TASKS.md, features.json, progress.txt | task, status, catatan antar sesi |
| docs/ | arsitektur, desain, panduan |
| .env.example, .gitignore | variabel tanpa nilai, file yang nggak di-commit |
| .claude/ | permission, hook test, rules, skill verify, agent reviewer |
| backend/ | engine acuan, unit test, skema database |

## Sengaja belum ada
- `CLAUDE.local.md`: preferensi pribadi lu, bikin sendiri kalau perlu.
- `.mcp.json`: belum ada tool luar yang dibutuhin.
- `frontend/`: dibikin di T-002.
- Data gerakan, makanan, harga, dan ilustrasi: butuh izin atau kerjaan manual.

## Peringatan
Angka kesehatan di PRD dan kode belum ditinjau ahli. Jangan dipakai orang lain sebelum
ditinjau pelatih, ahli gizi, dan dokter.
