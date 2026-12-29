# GymPlan frontend

PWA perencana latihan beban dan makan. Sudah berisi 3 panel fitur M3/M5 (`SymptomsPanel`,
`OfflineSetLogger`, `ExplainPanel`) dan uji aksesibilitas token/CSS (`a11y.test.tsx`).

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

Layar penuh SCR-01 sampai SCR-14 (login OTP/Google, onboarding, Rencana, Makan, Progres,
Profil), routing, API client dengan refresh JWT, migrasi `localStorage` → `IndexedDB`
(`PRD I1`), serta uji piksel browser nyata (`axe-core`/`pa11y`, zoom 200% di `NFR-005`/`006`).
