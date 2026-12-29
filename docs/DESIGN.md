# Desain GymPlan

## Arahan UI [ASUMSI], bebas diubah

- Dipakai satu tangan di gym: tombol utama di bawah, angka besar, sedikit ketikan.
- Mobile dulu, lebar acuan 360 px; mendukung mode terang dan gelap.
- Satu warna aksen hijau tua (#1F6F50); merah cuma buat bahaya dan hapus.
- Teks isi minimal 16 px; angka beban dan repetisi minimal 24 px.
- Sudut 8 px, jarak kelipatan 4 px, font sistem.
- Bahasa santai tapi jelas, tanpa nyalahin pengguna kalau bolos.
- Jangan pakai foto "sebelum dan sesudah" atau kalimat yang menilai bentuk badan.

## Layar (dari PRD bagian K)

## K1. Alur layar

```mermaid
flowchart TD
  A[SCR-01 Persetujuan] --> B[SCR-02 Usia]
  B --> C[SCR-03 Skrining]
  C -->|ditahan atau nonaktif| R[SCR-04 Rujukan]
  C -->|aktif| D[SCR-05 Data tubuh]
  D --> E[SCR-06 Preferensi]
  E --> H[SCR-07 Hari Ini]
  H --> S[SCR-08 Sesi]
  S --> G[SCR-09 Ganti gerakan]
  H --> P[SCR-10 Rencana]
  H --> M[SCR-11 Makan]
  M --> K[SCR-12 Kenapa segini]
  H --> T[SCR-13 Progres]
  H --> F[SCR-14 Profil]
```

Navigasi bawah: Hari Ini, Rencana, Makan, Progres, Profil.

## K2. Wireframe teks

```
SCR-01 Persetujuan
GymPlan menyusun rencana latihan dan makan.
Bukan pengganti tenaga kesehatan.
Kami memproses data kesehatanmu untuk menyusun rencana.
[Baca pemberitahuan privasi]
[ ] Saya setuju (layanan)
[ ] Saya setuju data diproses di Singapura
[Lanjut]   [Tidak setuju]

SCR-02 Usia
Tanggal lahir: [__/__/____]
[Lanjut]

SCR-03 Skrining (1 dari 10)
<teks pertanyaan>
[Ya] [Tidak] [Tidak ingin menjawab]

SCR-04 Rujukan
Rencana latihan ditahan dulu.
Alasan: <pertanyaan yang dijawab ya>
Konsultasikan ke <rujukan>.
[Saya sudah mendapat izin] tanggal [__/__/____]
[Lanjut tanpa rencana]

SCR-05 Data tubuh
Jenis kelamin untuk rumus: (Pria) (Wanita)
Tinggi [___] cm    Berat [___] kg
Aktivitas kerja: (Duduk) (Berdiri) (Fisik)
[Lanjut]

SCR-06 Preferensi
Target: (Otot) (Turun lemak) (Kekuatan)
Pengalaman [__] bulan     Sudah aktif 3 bulan? (Ya) (Tidak)
Hari: [Sn][Sl][Rb][Km][Jm][Sb][Mg]
Durasi: (30) (45) (60) (75) (90) menit
Alat: [daftar centang]
Cedera: [daftar area, nyeri atau riwayat]
Alergi: [daftar centang]
Pola makan [pilihan]   Anggaran per hari Rp[____]
[Buat rencana]

SCR-07 Hari Ini
Full A  ·  5 gerakan  ·  sekitar 35 menit
[Mulai sesi]   [Atur ulang]
Target: 1790 kkal · protein 112 g  [Kenapa segini?]
Berat hari ini [____] kg [Simpan]
Mengikuti target kemarin? [Ya] [Tidak]

SCR-08 Sesi
Goblet squat   3 × 8–12   RIR 2–3   istirahat 90 dtk
Set 1: beban [__] reps [__] RIR [__] [Simpan]
[Ganti gerakan]   [Ada nyeri atau gejala]
[Selesai sesi]

SCR-09 Ganti gerakan
Alasan: (Alat tidak ada) (Nyeri) (Tidak suka)
1. <pengganti>  2. <pengganti>  (maksimal 5)

SCR-10 Rencana
Antrean sesi: Full A, Full B, Full C
Volume per otot: dada 6, punggung 6
Peringatan: <jika ada>
[Ubah hari atau durasi]

SCR-11 Makan
Hari ini: 1790 kkal · P 112 · L 50 · K 223
Makan 1: <pokok> <lauk> <sayur>   Rp____
Makan 2: ...
Total Rp____  (harga per <tanggal>)
[Buat menu lain]

SCR-12 Kenapa segini?
BMR = 10×70 + 6,25×160 − 5×27 − 161 = 1404   [PAPER]
TDEE = 1404 × 1,55 = 2176   [ASUMSI]
Defisit = 385   [PAPER, binaragawan]
Sumber: <daftar>   Batasan: <teks>

SCR-13 Progres
Grafik berat rata-rata 7 hari
Grafik beban per gerakan
Sesi selesai minggu ini: 2 dari 3

SCR-14 Profil
[Ubah data] [Skrining ulang] [Persetujuan]
[Unduh data] [Ajukan keberatan] [Hapus akun]
```

Pada status gizi tersembunyi, SCR-11, SCR-12, kolom berat, dan target di SCR-07 tidak tampil.

## K3. Keadaan kosong, loading, dan gagal

| Layar | Kosong | Loading | Gagal |
|---|---|---|---|
| SCR-01 sampai SCR-06 | tidak berlaku | tombol nonaktif dengan teks "Menyimpan" | isian tetap ada, tombol "Coba lagi" |
| SCR-07 | "Belum ada rencana" dan tombol buat | kerangka kartu | tampilkan rencana tersimpan dengan label luring |
| SCR-08 | tidak berlaku | tampil dari penyimpanan lokal | set masuk antrean dengan label "belum tersinkron" |
| SCR-09 | "Tidak ada pengganti yang sesuai" dan alasannya | daftar kerangka | "Perlu koneksi" |
| SCR-10 | "Belum ada rencana" | kerangka daftar | rencana tersimpan |
| SCR-11 | "Belum ada menu dalam filter ini" | kerangka daftar | target tersimpan dan tombol coba lagi |
| SCR-12 | tidak berlaku | kerangka teks | "Penjelasan butuh koneksi" |
| SCR-13 | "Catat 2 sesi atau 3 timbang untuk melihat grafik" | kerangka grafik | tombol coba lagi |
| SCR-14 | tidak berlaku | indikator pada tombol | pesan error dengan kode |

Loading lebih dari 10 detik dianggap gagal [ASUMSI].

## K4. Aksesibilitas

NFR-005, NFR-006, NFR-007, NFR-010, dan NFR-011 berlaku di semua layar. Grafik punya ringkasan teks, semua aksi bisa dilakukan lewat keyboard, dan timer istirahat punya tanda visual serta getar opsional.
