import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

const tokensCss = readFileSync(resolve(import.meta.dirname, 'styles/tokens.css'), 'utf8')
const globalCss = readFileSync(resolve(import.meta.dirname, 'styles/global.css'), 'utf8')
const indexHtml = readFileSync(resolve(import.meta.dirname, '../index.html'), 'utf8')

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '')
  const num = parseInt(clean, 16)
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255]
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((channel) => {
    const s = channel / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrastRatio(fg: string, bg: string): number {
  const l1 = relativeLuminance(fg)
  const l2 = relativeLuminance(bg)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}

function parseTokens(block: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const match of block.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/gi)) {
    out[match[1]] = match[2].trim()
  }
  return out
}

describe('Accessibility & zoom conformance (NFR-005, NFR-006, NFR-007, NFR-010, NFR-011)', () => {
  it('NFR-006: meets >= 4.5:1 text contrast in both light and dark token themes', () => {
    const [lightSection, darkSection = ''] = tokensCss.split('@media (prefers-color-scheme: dark)')
    const light = parseTokens(lightSection)
    const dark = { ...light, ...parseTokens(darkSection) }

    expect(contrastRatio(light['--color-text'], light['--color-bg'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(light['--color-text-muted'], light['--color-surface'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(light['--color-accent'], light['--color-bg'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#ffffff', light['--color-accent'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#ffffff', light['--color-danger'])).toBeGreaterThanOrEqual(4.5)

    expect(contrastRatio(dark['--color-text'], dark['--color-bg'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(dark['--color-text-muted'], dark['--color-surface'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(dark['--color-accent'], dark['--color-bg'])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#0b1f16', dark['--color-accent'])).toBeGreaterThanOrEqual(4.5)
  })

  it('NFR-005 & NFR-007: allows 200% zoom and enforces 48px touch target minimum', () => {
    expect(indexHtml).toMatch(/lang="id"/i)
    expect(indexHtml).not.toMatch(/user-scalable\s*=\s*no/i)
    expect(indexHtml).not.toMatch(/maximum-scale\s*=\s*1(\.0)?\b/i)
    expect(tokensCss).toMatch(/--touch-min:\s*48px;/)
    expect(globalCss).toMatch(/\.button\s*{[^}]*min-height:\s*var\(--touch-min\);/s)
    expect(globalCss).toMatch(/\.input\s*{[^}]*min-height:\s*var\(--touch-min\);/s)
    expect(globalCss).toMatch(/:focus-visible/)
    expect(globalCss).not.toMatch(/outline\s*:\s*none/i)
  })

  it('NFR-010 & NFR-011: every control has a label, heading order is logical, status uses text', () => {
    const { container } = render(<App />)

    // Heading hierarchy: single h1, no skips.
    const headings = Array.from(container.querySelectorAll('h1, h2, h3, h4, h5, h6'))
    expect(headings.filter((h) => h.tagName === 'H1')).toHaveLength(1)
    let prev = 1
    for (const h of headings) {
      const level = Number(h.tagName[1])
      expect(level - prev).toBeLessThanOrEqual(1)
      prev = level
    }

    // Every button has non-empty accessible name.
    for (const btn of screen.getAllByRole('button')) {
      expect(btn.textContent?.trim() || btn.getAttribute('aria-label')).toBeTruthy()
    }

    // Every input/select has an associated <label htmlFor=...>.
    for (const field of container.querySelectorAll('input, select, textarea')) {
      const id = field.getAttribute('id')
      expect(id).toBeTruthy()
      const label = container.querySelector(`label[for="${id}"]`)
      expect(label?.textContent?.trim()).toBeTruthy()
    }

    // SAFE-015 notice carries explicit text label (not color alone).
    expect(screen.getByText(/bukan pengganti tenaga kesehatan/i)).toBeInTheDocument()
  })
})
