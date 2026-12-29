---
paths:
  - "backend/**"
---
# Data kesehatan
- ID pengguna selalu dari token, nggak pernah dari isi request (NFR-014).
- Tiap tabel berisi data pengguna punya RLS dan test akses silang (NFR-008).
- Jangan log jawaban skrining, berat, atau token (NFR-017).
- Data contoh di test harus karangan, bukan data orang asli.
