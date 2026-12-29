# Panduan Bikin Project Pakai Claude Code

Disusun 28 Des 2026 dari docs resmi, tulisan praktisi, dan satu studi. Fitur Claude Code cepet berubah, jadi cek docs kalau ada command yang beda.

## Cek dulu: akses

Claude Code **nggak termasuk paket Free**. Butuh Pro ($20/bulan, atau $17 kalau bayar tahunan), paket di atasnya, atau API key. Kuota Pro dipakai bareng sama chat Claude. Diskon mahasiswa perorangan belum ada (dicek situs pihak ketiga per 13 Des 2026), jadi tanya apakah kampus lu punya program.

## 0. Install dan login

Buka terminal, jalanin satu baris sesuai OS:

```bash
# macOS, Linux, WSL
curl -fsSL https://claude.ai/install.sh | bash
```

```powershell
# Windows PowerShell
irm https://claude.ai/install.ps1 | iex
```

Di Windows, pasang juga [Git for Windows](https://git-scm.com/downloads/win) biar Claude bisa pakai Bash. Tanpa itu dia pakai PowerShell.

Terus masuk ke folder project dan mulai. Pertama kali bakal diminta login lewat browser:

```bash
cd folder-project
claude
```

Kalau `claude` nggak dikenali, biasanya folder install-nya belum masuk PATH.

## Ringkasan

1. Tulis hanya hal yang **nggak bisa Claude tebak dari kode**.
2. Kasih dia **cara ngecek** kerjaannya (test, build, lint, screenshot).
3. **Review rencana** sebelum ngoding, buat task yang nggak sepele.
4. Aturan yang **nggak boleh dilanggar** taruh di hook atau permission, bukan di CLAUDE.md.
5. `/clear` tiap ganti task.

## 1. Struktur file

```
project/
├── CLAUDE.md               # wajib: instruksi inti, pendek
├── CLAUDE.local.md         # opsional: preferensi pribadi (gitignore)
├── PRD.md                  # apa yang dibikin
├── TASKS.md                # task + kriteria selesai
├── .env.example            # nama variabel tanpa nilai asli
├── docs/
│   ├── ARCHITECTURE.md     # keputusan desain, skema DB, API
│   └── DESIGN.md           # arahan UI
├── .mcp.json               # opsional: tool luar
└── .claude/
    ├── settings.json       # permission + hooks
    ├── rules/              # aturan khusus folder tertentu
    ├── skills/             # prosedur yang diulang
    └── agents/             # subagent, misalnya reviewer
```

Jangan bikin semuanya di awal. Mulai dari CLAUDE.md, PRD.md, TASKS.md. Sisanya nyusul kalau ada kebutuhannya.

## 2. CLAUDE.md

**Isi:** command test/build, konvensi yang nggak kelihatan dari kode, jebakan di project, keputusan yang nggak ada di repo, dan hal yang udah dua kali lu koreksi.

**Jangan isi:** struktur folder lengkap dan arsitektur yang bisa dibaca dari kode, atau aturan gaya kode yang bisa diurus linter.

```markdown
# Nama Project
Satu kalimat: aplikasi apa, buat siapa.

## Command
- Install: npm install
- Test satu file: npm test -- path/file.test.js
- Lint: npm run lint
- Build: npm run build

## Konvensi
- Pakai X, jangan Y, karena Z.

## Jebakan
- Test integrasi butuh DATABASE_URL, lihat .env.example

## Dokumen (baca kalau relevan)
- PRD.md: requirement
- docs/ARCHITECTURE.md: skema dan API
- TASKS.md: progress
```

- Dokumen panjang cukup disebut namanya. Kalau ditulis `@PRD.md`, isinya ikut dimuat tiap sesi.
- Panjang: docs resmi nyaranin di bawah 200 baris. HumanLayer punya mereka di bawah 60.
- `/init` bisa buat draf awal, tapi pangkas. HumanLayer malah nyaranin tulis manual.
- Cek filenya kebaca: `/context`.

**Kata studi:** penelitian soal AGENTS.md (file sejenis) nemu file konteks nggak naikin tingkat keberhasilan secara signifikan dan nambah biaya lebih dari 20%. Yang ditulis manusia lebih bagus daripada yang di-generate AI. Jadi: sedikit tapi penting.

## 3. PRD.md dan TASKS.md

Kalau idenya masih mentah, suruh Claude wawancara lu:

```
Gue mau bikin [ide], tapi belum mateng. Wawancarain gue sampai
lu bisa nulis spec-nya, terus simpen ke PRD.md.
```

PRD minimal: masalah, pengguna, fitur utama, **yang nggak dikerjain**, kriteria berhasil.

```markdown
- [ ] Task 1: login
  - Selesai kalau: user bisa login, password salah ditolak
  - Cek: npm test -- auth
  - Di luar scope: login Google
```

Setelah PRD jadi, mulai **sesi baru** buat ngoding.

### Kalau PRD udah ada dan panjang

Lewati wawancara. Taruh file-nya di project sebagai `PRD.md`, jangan di-`@`, lalu pecah jadi task:

```
Baca PRD.md. Bikin TASKS.md per milestone: tiap task satu requirement
(sebut ID-nya), ada "selesai kalau", command buat ngecek, dan yang di luar
scope. Kalau ada requirement yang ambigu atau bertentangan, tanya dulu.
Jangan ngoding.
```

Kalau PRD punya contoh hitung atau unit test, jadiin itu test pertama. Aturan keselamatan juga harus jadi test, jangan cuma ditulis di CLAUDE.md.

## 4. Alur kerja

### Task kecil
Langsung prompt yang spesifik: file mana, gejalanya apa, "beres" itu kayak gimana.

```
Login gagal setelah session timeout. Cek refresh token di src/auth/,
bikin test yang gagal dulu, baru benerin.
```

### Task sedang atau besar

1. **Riset:** `Pelajari folder X sampai paham, tulis temuannya di research.md.`
2. **Rencana:** `Tulis plan.md: pendekatan, file yang diubah, trade-off.`
3. **Anotasi:** buka plan.md, tambahin catatan, lalu: `Update plan sesuai catatan gue. Jangan implement dulu.` Ulang sampai cocok.
4. **Eksekusi:** `Implement sesuai plan.md, tandai progress-nya, jalanin test.`
5. **Review, commit, `/clear`.**

Ini alur Boris Tane. Dia lebih milih file plan.md sendiri daripada plan mode bawaan. Plan mode (Shift+Tab buat ganti mode) lebih praktis kalau lu nggak butuh anotasi.

Tip: kalau ada contoh implementasi yang bagus, kasih ke Claude sebagai referensi.

## 5. Verifikasi

- Minta **bukti**: command yang dijalanin dan outputnya, bukan cuma "udah jalan".
- Buat UI, bandingin screenshot sama desain.
- `/verify` buat build dan jalanin aplikasinya.
- `/code-review` buat review diff pakai subagent baru.

```
Pakai subagent buat review diff ini terhadap PRD.md. Laporin requirement
yang kelewat dan bug yang ngaruh ke hasil. Abaikan soal gaya.
```

Reviewer yang disuruh nyari masalah pasti nemu sesuatu. Nggak semua harus diturutin.

## 6. Aturan wajib: permission dan hooks

CLAUDE.md itu saran. `.claude/settings.json` yang beneran maksa:

```json
{
  "permissions": {
    "ask": ["Bash(git push *)"],
    "deny": ["Read(./.env)", "Read(./secrets/**)"]
  },
  "hooks": {
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "npm test 1>&2 || exit 2" }
        ]
      }
    ]
  }
}
```

- Hook `Stop` di atas bikin Claude lanjut benerin kalau test gagal.
- `deny` Read nggak nahan script yang buka file sendiri. Buat lebih ketat, nyalain `/sandbox` (macOS, Linux, WSL2).

## 7. Skills, rules, subagent, MCP

| Butuh | Pakai |
|---|---|
| Prosedur berulang (deploy, rilis) | `.claude/skills/<nama>/SKILL.md` |
| Aturan cuma buat folder tertentu | `.claude/rules/` dengan `paths:` |
| Reviewer independen | `.claude/agents/reviewer.md` |
| Akses sistem luar | CLI dulu (misal `gh`), baru MCP |

Contoh reviewer:

```markdown
---
name: reviewer
description: Review perubahan terhadap spec setelah fitur selesai.
tools: Read, Grep, Glob
---
Bandingkan file yang berubah dengan spec. Laporkan hanya
requirement yang kurang dan bug nyata.
```

Subagent makan token tambahan, dan nggak otomatis bikin jawaban lebih pinter.

## 8. Kelola sesi

| Command | Fungsi |
|---|---|
| `Esc` | stop pas Claude mulai melenceng |
| `/rewind` | balik ke titik sebelumnya |
| `/clear` | mulai bersih |
| `claude -c` | lanjutin sesi terakhir di folder ini (dari terminal) |
| `claude -r` atau `/resume` | pilih sesi lama |
| `/compact <fokus>` | ringkas percakapan |
| `/usage` | cek pemakaian |
| `/effort` | atur seberapa dalam mikirnya |

- Udah dua kali koreksi masih salah: `/clear`, tulis ulang prompt-nya.
- Rewind nggak balikin file yang diubah lewat command Bash, jadi tetep pakai git.
- Docs resmi bilang "think hard" sekarang cuma teks biasa; pakai `/effort`.

## 9. Plugin dan framework

Mulai polos. Satu tulisan Okt 2026 nggak nemu tes independen yang nunjukin Superpowers, Spec Kit, atau sejenisnya ngalahin Claude Code polos.

| Masalah yang lu alamin | Coba |
|---|---|
| Sering salah bikin fitur | OpenSpec (ringan) atau Spec Kit (lebih berat) |
| Sering skip test | Superpowers |

Jangan tumpuk dua framework. Baca isi hook-nya sebelum install.

## 10. Project panjang (lintas banyak sesi)

Tiap sesi mulai tanpa ingatan. Pola dari tim engineering Anthropic:

- `features.json`: daftar fitur, semuanya `"passes": false` di awal. Claude cuma boleh ubah status itu setelah dites.
- `progress.txt`: catatan apa yang udah dikerjain.
- Commit tiap fitur selesai.
- Satu fitur per sesi.

```
Baca progress.txt dan git log. Cek app masih jalan. Kerjain satu
fitur di features.json yang belum lolos, tes end-to-end, commit,
terus update progress.txt.
```

## 11. Biar tetep paham kodenya

Penting buat tugas kuliah. Satu preprint dengan 54 mahasiswa CS nemu yang pakai agent lebih cepet dan akurat di tugas awal, tapi pemahaman atas kodenya sendiri jauh lebih rendah. Tesnya pakai Aider + GPT-4.1 di tugas web kecil, bukan Claude Code.

Yang berhubungan sama pemahaman lebih baik (masih eksploratif):

- Review perubahan per file, jangan auto-accept.
- Tulis prompt yang teknis, jangan copas soal tugas.
- Minta kode yang ringkas.

```
Jelasin perubahan barusan, terus kasih gue 3 pertanyaan buat
ngetes gue paham apa nggak.
```

Cek juga aturan dosen soal pemakaian AI.

## 12. Keamanan

- Jangan taruh secret asli di repo, pakai `.env` + `deny`.
- Baca isi skill, plugin, dan hook orang lain sebelum install.
- Pasang MCP server cuma dari sumber yang lu percaya. Anthropic nggak ngaudit MCP pihak ketiga.
- Hati-hati nyuruh Claude baca konten dari luar, karena bisa berisi instruksi jebakan (prompt injection).

## 13. Kebiasaan yang bikin makin bagus

- Claude salah: tanya konteks apa yang kurang, terus masukin ke CLAUDE.md kalau bakal kejadian lagi.
- Bikin skill `verify` yang isinya cara jalanin app dan nyoba ngerusaknya.
- Jangan percaya perasaan "jadi lebih cepet" mentah-mentah. Riset METR soal dampak AI ke kecepatan developer hasilnya masih belum pasti.

## 14. Checklist mulai project

- [ ] Install Claude Code dan login
- [ ] `git init` dan `.gitignore` (`.env`, `CLAUDE.local.md`)
- [ ] PRD.md (pakai prompt wawancara)
- [ ] CLAUDE.md pendek
- [ ] TASKS.md dengan kriteria selesai
- [ ] Setup test dan lint duluan
- [ ] `deny` buat `.env`
- [ ] Kerjain satu task, verifikasi, commit, `/clear`

## Sumber

- [Docs resmi: best practices](https://code.claude.com/docs/en/best-practices.md)
- [Docs resmi: quickstart](https://code.claude.com/docs/en/quickstart)
- [Boris Tane: How I Use Claude Code](https://boristane.com/blog/how-i-use-claude-code/)
- [HumanLayer: Writing a good CLAUDE.md](https://www.humanlayer.dev/blog/writing-a-good-claude-md)
- [Studi: Evaluating AGENTS.md](https://arxiv.org/abs/2602.11988)
- [Wider: perbandingan framework](https://wider-group.com/blog/which-claude-code-framework)
- [Thread Hacker News](https://news.ycombinator.com/item?id=47106686) (dibaca sebagian)
- [Anthropic: harness untuk agent jangka panjang](https://anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- [Preprint: produktivitas vs pemahaman](https://arxiv.org/pdf/2607.26375) (dibaca sebagian)
- [Docs keamanan Claude Code](https://code.claude.com/docs/en/security)
- [Cara Boris Cherny pakai Claude Code](https://news.sulat.com/2026/12/24/boris-cherny-claude-code-workflow/)
- [Ringkasan riset METR](https://www.matthewswong.com/en/blog/metr-developer-productivity-2026-uplift-update/)
- [Harga Claude Code](https://www.morphllm.com/claude-code-pricing)
- [Diskon mahasiswa](https://whizi.io/resources/claude-code-discount/)
