# GymPlan Design System — Master

> Synthesized with `ui-ux-pro-max-skill` (`minimalism-and-swiss-style`, UX rules for safe areas, compact label overflow, reduced motion, inline errors, tabular numerals, and non-color indicators) and locked to `docs/DESIGN.md` brand constraints.

## Visual Direction
- **Style:** Calm, spacious, Swiss-minimal fitness & health utility (mobile-first, one-handed gym use).
- **Canvas vs Surface:** Subtle cool-neutral canvas (`#f3f5f4` light / `#0b1120` dark) behind elevated crisp cards (`#ffffff` light / `#111827` dark) with `1px` borders and restrained shadows — zero visual clutter, zero neon gradients.
- **Brand Accent (locked per `docs/DESIGN.md`):** Deep green `#1f6f50` (light) / `#4ade9d` (dark). Red `#b3261e` is reserved **exclusively** for danger, emergency red flags (`112`/`119`), and destructive actions (`Hapus akun`).

## Typography & Hierarchy
- **Font stack:** System UI sans-serif (`--font-system`) — zero external font requests so offline PWA renders immediately with zero FOIT.
- **Scale:**
  - Brand / section title: `20–26px`, weight `700–800`, tight tracking (`-0.02em`)
  - Body text: `16px` minimum (`--text-body`), line-height `1.5`
  - Numeric figures (load, reps, RIR, timer, calories): `24px+` (`--text-figure`), `font-variant-numeric: tabular-nums`
  - Compact metadata/labels: `12–14px`, `white-space: nowrap` on pills/badges

## Spacing, Layout & Safe Areas
- **Grid:** 4px/8px rhythm (`--space-1`..`--space-8`), single-column centered container (`max-width: 600px`).
- **Fixed bars:** Sticky top header and fixed 5-tab bottom nav respect `env(safe-area-inset-top/bottom)` with matching `scroll-padding-top/bottom` so keyboard focus is never obscured (`WCAG 2.2 AA`).
- **Touch targets:** All interactive controls enforce `min-width` / `min-height: 48px` (`--touch-min`, `NFR-007`) and `touch-action: manipulation`.

## Accessibility & Motion
- **Contrast:** ≥ 4.5:1 for all text and muted text in both light and dark themes (`NFR-006`).
- **Non-color cues:** Every status, warning, disclaimer (`SAFE-015`), and badge pairs color with explicit text and/or SVG icons (`NFR-011`).
- **Icons:** Inline vector SVG only (`20px`, `stroke-width: 2`, consistent outline style). Decorative icons carry `aria-hidden="true"`. Zero emoji structural icons.
- **Motion:** Subtle `140–220ms` color/opacity/elevation transitions; zero layout-shifting press transforms; `@media (prefers-reduced-motion: reduce)` honored globally.
- **Forms & Feedback:** Visible `<label htmlFor>`, inline `role="alert"` errors near fields, `aria-invalid` / `aria-describedby`, and double confirmation on destructive actions.
