# GymPlan frontend

PWA perencana latihan beban dan makan. Sudah berisi:
- Navigasi bawah 5 tab (`Hari Ini`, `Rencana`, `Makan`, `Progres`, `Profil`) sesuai `PRD K1`.
- Alur interaktif `SCR-01`–`SCR-06` (`OnboardingFlow`), `SCR-07`–`SCR-08` (`OfflineSetLogger`, `SymptomsPanel`), `SCR-09`–`SCR-10` (`PlanPanel`), `SCR-11` (`MealPanel`), `SCR-12` (`ExplainPanel`), `SCR-13` (`ProgressPanel`), dan `SCR-14` (`ProfilePanel`).
- `src/lib/offlineStore.ts` (IndexedDB `gymplan-db` dengan fallback `localStorage`, `PRD I1`), dimirror oleh `SymptomsPanel` & `OfflineSetLogger`.
- `src/lib/api.ts` (API client timeout 10 detik `PRD K3` & envelope error `PRD I7`), dipakai oleh semua panel.
- Uji aksesibilitas token/CSS (`a11y.test.tsx`) + audit Chromium Playwright pada seluruh 5 tab + `SCR-01` (360px/320px/zoom 200% tanpa overflow, semua tombol ≥48px, 0 error console).

## Install & jalankan

```sh
npm install
npm run dev      # http://localhost:5173
```

Dev server meneruskan `/v1` ke backend `http://localhost:8000` (lihat `vite.config.ts`).

## Cek wajib

```sh
npm run lint     # ESLint 9 flat config + jsx-a11y
npm test         # Vitest + Testing Library (jsdom)
npm run build    # tsc -b && vite build
```

## Catatan arsitektur

- Semua angka kalori, makro, set, dan beban dihitung di `backend/app/engine/`.
  Frontend cuma menampilkan hasil API, tidak menghitung ulang.
- Jangan taruh rahasia di env berawalan `VITE_`; nilainya ikut terkirim ke browser.
- `public/sw.js` hanya menyimpan shell statis. Jangan pernah men-cache `/v1` atau
  permintaan lintas origin.
- Token desain (aksen `#1F6F50`, radius 8 px, spasi kelipatan 4 px, target sentuh 48 px)
  ada di `src/styles/tokens.css` dan mengikuti `docs/DESIGN.md`.
- `src/test/setup.ts` memuat `@testing-library/jest-dom/vitest`; `src/vite-env.d.ts`
  mendeklarasikan env `VITE_*` yang dipakai.

## Belum dikerjakan

Audit `axe-core` otomatis pada seluruh state error/loading serta konfigurasi env produksi
(`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`) untuk mengaktifkan login OTP email & Google.
