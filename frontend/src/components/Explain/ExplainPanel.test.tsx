import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ExplainPanel } from './ExplainPanel'

const SAMPLE_RESPONSE = {
  target: {
    kcal: 1790,
    protein_g: 112,
    fat_g: 50,
    carb_g: 223,
    fiber_g: 32,
    water_ml: 2350,
  },
  explain: [
    {
      item: 'bmr',
      formula: '10×70 + 6.25×160 − 5×27 - 161',
      value: 1404,
      label: 'PAPER',
      sources: ['E-01', 'E-02', 'E-03'],
      limitation: 'Belum divalidasi pada orang Indonesia.',
    },
    {
      item: 'protein',
      formula: '1,6 × min(70; 27,5 × ((160/100))²)',
      value: 112,
      label: 'PAPER',
      sources: ['N-01'],
      limitation: 'Berat acuan dibatasi 27,5 × tinggi kuadrat (asumsi).',
    },
  ],
  rule_version: '1.0.0',
}

describe('ExplainPanel (FR-012, TC-012)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('shows formula, value, evidence label, sources, and limitation when opened', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => SAMPLE_RESPONSE,
      }),
    )

    render(<ExplainPanel getAuthToken={() => 'jwt-123'} />)

    const trigger = screen.getByRole('button', { name: /kenapa segini\?/i })
    expect(trigger).toHaveAttribute('aria-expanded', 'false')

    fireEvent.click(trigger)

    expect(await screen.findByText(/10×70 \+ 6\.25×160/i)).toBeInTheDocument()
    expect(trigger).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('1404')).toBeInTheDocument()
    expect(screen.getAllByText('PAPER').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText(/E-01, E-02, E-03/)).toBeInTheDocument()
    expect(screen.getByText(/belum divalidasi pada orang indonesia/i)).toBeInTheDocument()
    expect(screen.getByText(/N-01/)).toBeInTheDocument()
    expect(screen.getByText(/versi aturan 1\.0\.0/i)).toBeInTheDocument()
    // Ensure there is no chat input box (FR-012 v1.0: tanpa chat).
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('shows a safe blocked message without numbers on 403 STATUS_BLOCKED (SAFE-014)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValueOnce({
        ok: false,
        status: 403,
        json: async () => ({
          error: {
            code: 'STATUS_BLOCKED',
            message: 'Target gizi belum bisa dibuat.',
            field: null,
          },
        }),
      }),
    )

    render(<ExplainPanel />)
    fireEvent.click(screen.getByRole('button', { name: /kenapa segini\?/i }))

    const notice = await screen.findByText(/target gizi belum bisa dibuat/i)
    expect(notice.closest('[role="status"]')).toBeInTheDocument()
    expect(screen.queryByText(/1790/)).not.toBeInTheDocument()
  })
})
