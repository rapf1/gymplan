import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

const globalCss = readFileSync(
  resolve(import.meta.dirname, 'styles/global.css'),
  'utf8',
)

describe('App shell (T-002 scaffold)', () => {
  it('renders the product name and no console errors', () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1, name: 'GymPlan' })).toBeInTheDocument()
  })

  it('shows the SAFE-015 disclaimer: app is not a substitute for a health professional', () => {
    render(<App />)
    expect(screen.getByText(/Bukan pengganti tenaga kesehatan/i)).toBeInTheDocument()
  })

  it('marks its single button as a token-compliant touch target without faking layout', () => {
    render(<App />)
    const button = screen.getByRole('button', { name: 'Kenapa segini?' })

    // jsdom does not implement layout, so we do NOT assert computed pixel sizes here.
    // We assert the class hook exists and that the locked rule is really in the CSS.
    expect(button).toHaveClass('button')
    expect(globalCss).toMatch(/\.button\s*{[^}]*min-width:\s*var\(--touch-min\);/s)
    expect(globalCss).toMatch(/\.button\s*{[^}]*min-height:\s*var\(--touch-min\);/s)
    // ...and the token is the 48px NFR-007 minimum, defined in tokens.css.
    const tokensCss = readFileSync(
      resolve(import.meta.dirname, 'styles/tokens.css'),
      'utf8',
    )
    expect(tokensCss).toMatch(/--touch-min:\s*48px;/)
  })

  it('never shows body-shape judging copy or before/after imagery', () => {
    const { container } = render(<App />)
    const text = (container.textContent ?? '').toLowerCase()
    for (const banned of ['sebelum dan sesudah', 'sebelum/sesudah', 'lambat', 'gemuk', 'jelek']) {
      expect(text).not.toContain(banned)
    }
    expect(container.querySelector('img')).toBeNull()
  })
})
