---
paths:
  - "backend/app/engine/**"
---
# Aturan rule engine
- Tulis test dulu buat tiap perubahan angka, pakai contoh dari PRD.md bagian F.
- Tiap angka baru punya label di komentar: PAPER, PEDOMAN, HEURISTIK, atau ASUMSI.
- Jangan ubah ambang SAFE-xxx tanpa diminta eksplisit. Kalau PRD bertentangan, tanya.
- Kalau aturan berubah, naikkan RULE_VERSION di app/engine/__init__.py.
